"""SQL Query Execution & History Handler for executing queries in user's isolated PostgreSQL sandbox."""

import datetime
import decimal
import json
import logging
import math
import os
import re
import time
import uuid

import boto3
from pg8000.exceptions import DatabaseError

from lambdas.shared import db
from lambdas.shared.response import internal_error, json_object

logger = logging.getLogger(__name__)

DISALLOWED_PATTERN = re.compile(
    r"\b(ALTER\s+SYSTEM|DROP\s+DATABASE|CREATE\s+DATABASE|CREATE\s+ROLE|ALTER\s+ROLE|ALTER\s+USER|DROP\s+ROLE|GRANT\b|REVOKE\b|SET\s+ROLE|RESET\s+ROLE)\b",
    re.IGNORECASE,
)

MAX_ROWS = 1000
# Rows are also cut when their JSON passes this size. A Lambda may return 6 MB, and the body is
# escaped once more inside that response, which can double it.
MAX_RESULT_BYTES = 2 * 1024 * 1024
# Statements that return rows without changing data; these are fetched through a cursor.
READ_COMMANDS = ("SELECT", "WITH", "VALUES", "TABLE")
# Whitespace, comments and opening brackets that may come before a statement's first keyword.
LEADING_NOISE = re.compile(r"(?:\s+|--[^\n]*|/\*.*?\*/|\()+", re.DOTALL)


def statement_keyword(sql):
    """First keyword of a statement, upper-cased: ``-- note\\n(select 1)`` gives ``SELECT``."""
    noise = LEADING_NOISE.match(sql)
    word = re.match(r"[A-Za-z]+", sql[noise.end():] if noise else sql)
    return word.group(0).upper() if word else ""
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")


def cors_headers():
    return {
        "Content-Type": "application/json",
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "Content-Type,Authorization,X-User-Id",
        "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
    }


def json_serializer(obj):
    if isinstance(obj, (datetime.date, datetime.datetime, datetime.time)):
        return obj.isoformat()
    if isinstance(obj, decimal.Decimal):
        if not obj.is_finite():
            return str(obj)
        return float(obj) if obj % 1 != 0 else int(obj)
    if isinstance(obj, uuid.UUID):
        return str(obj)
    if isinstance(obj, bytes):
        return obj.hex()
    return str(obj)


def json_numbers(value):
    """Keep PostgreSQL special numbers readable in strict JSON, including arrays."""
    if isinstance(value, float) and not math.isfinite(value):
        return "NaN" if math.isnan(value) else ("Infinity" if value > 0 else "-Infinity")
    if isinstance(value, dict):
        return {key: json_numbers(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_numbers(item) for item in value]
    return value


def result_json(value):
    """Use the same wire representation for row budgets and API responses."""
    return json.dumps(json_numbers(value), default=json_serializer, allow_nan=False)


def rows_that_fit(rows, max_bytes):
    """Return how many leading rows have at most ``max_bytes`` of JSON between them."""
    size = 0
    for count, row in enumerate(rows):
        size += len(result_json(row)) + 1  # ASCII output, so characters are bytes
        if size > max_bytes:
            return count
    return len(rows)


def extract_user_id(event):
    # 1. จาก Authorizer Context (JWT Claims หรือ Lambda Context)
    jwt_claims = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("jwt", {})
        .get("claims", {})
    )
    if jwt_claims.get("sub") or jwt_claims.get("username"):
        return jwt_claims.get("sub") or jwt_claims.get("username")

    authorizer_ctx = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("lambda", {})
    )
    if authorizer_ctx.get("user_id"):
        return authorizer_ctx["user_id"]

    # 2. ถอดรหัสจาก Authorization Header โดยตรง
    headers = {str(k).lower(): v for k, v in (event.get("headers") or {}).items()}
    auth_header = headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        try:
            from lambdas.shared.auth_utils import decode_jwt

            claims = decode_jwt(auth_header[7:].strip())
            if claims.get("sub"):
                return claims["sub"]
        except Exception:
            pass

    return None


def record_query_history(
    user_id, sql, execution_time_ms=0, status="SUCCESS", row_count=0, error_msg=None, total_rows=None
):
    """บันทึกประวัติคำสั่ง SQL ลงใน DynamoDB sqlpg-playgrounds (เก็บไม่เกิน 30 รายการล่าสุด)"""
    if total_rows is not None:
        row_count = total_rows
    table_name = os.environ.get("PLAYGROUNDS_TABLE", "sqlpg-playgrounds")
    try:
        table = boto3.resource("dynamodb", region_name=AWS_REGION).Table(table_name)
        now_ts = int(time.time())
        history_item = {
            "query_id": uuid.uuid4().hex[:8],
            "sql": sql.strip(),
            "executed_at": now_ts,
            "execution_time_ms": decimal.Decimal(str(round(float(execution_time_ms), 2))),
            "status": status,
            "row_count": int(row_count),
        }
        if error_msg:
            history_item["error"] = str(error_msg)[:200]

        # ดึงประวัติเดิมเพื่อ Append รายการใหม่
        resp = table.get_item(
            Key={"user_id": user_id}, ProjectionExpression="query_history"
        )
        current_history = resp.get("Item", {}).get("query_history", [])
        if not isinstance(current_history, list):
            current_history = []

        # เก็บคำสั่งใหม่ไว้บนสุด ไม่เกิน 30 รายการ
        updated_history = [history_item] + current_history[:29]

        table.update_item(
            Key={"user_id": user_id},
            UpdateExpression="SET last_active_at = :now, query_history = :hist",
            ConditionExpression="#s = :active",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={
                ":active": "ACTIVE",
                ":now": now_ts,
                ":hist": updated_history,
            },
        )
    except Exception as exc:
        logger.warning("Could not record query history for %s: %s", user_id, exc)


def get_query_history(user_id, limit=30):
    """ดึงประวัติการรันคำสั่ง SQL ของผู้ใช้จาก DynamoDB"""
    table_name = os.environ.get("PLAYGROUNDS_TABLE", "sqlpg-playgrounds")
    try:
        table = boto3.resource("dynamodb", region_name=AWS_REGION).Table(table_name)
        resp = table.get_item(
            Key={"user_id": user_id}, ProjectionExpression="query_history"
        )
        history = resp.get("Item", {}).get("query_history", [])
        if not isinstance(history, list):
            history = []
        return history[:limit]
    except Exception as exc:
        logger.warning("Could not fetch query history for %s: %s", user_id, exc)
        return []


def lambda_handler(event, context):
    http_method = (
        event.get("requestContext", {}).get("http", {}).get("method")
        or event.get("httpMethod", "POST")
    ).upper()
    raw_path = event.get("rawPath", event.get("path", ""))

    if http_method == "OPTIONS":
        return {"statusCode": 200, "headers": cors_headers(), "body": ""}

    user_id = extract_user_id(event)
    if not user_id:
        return {
            "statusCode": 401,
            "headers": cors_headers(),
            "body": json.dumps({"error": "Unauthorized: user_id is required"}),
        }

    try:
        db.validate_user_id(user_id)
    except ValueError as e:
        return {
            "statusCode": 400,
            "headers": cors_headers(),
            "body": json.dumps({"error": str(e)}),
        }

    # 1. GET: เส้นทางดึงประวัติ Query History
    if http_method == "GET" or "history" in raw_path:
        params = event.get("queryStringParameters") or {}
        try:
            limit = int(params.get("limit", 30))
            if not 1 <= limit <= 30:
                raise ValueError
        except (TypeError, ValueError):
            return {"statusCode": 400, "headers": cors_headers(),
                    "body": json.dumps({"error": "limit must be an integer between 1 and 30"})}
        history = get_query_history(user_id, limit=limit)
        return {
            "statusCode": 200,
            "headers": cors_headers(),
            "body": json.dumps(
                {
                    "status": "success",
                    "user_id": user_id,
                    "count": len(history),
                    "history": history,
                },
                default=json_serializer,
            ),
        }

    if http_method != "POST":
        return {
            "statusCode": 405,
            "headers": cors_headers(),
            "body": json.dumps({"error": f"Method {http_method} not allowed"}),
        }

    # 2. POST: เส้นทางรันคำสั่ง SQL
    try:
        body = json_object(event)
    except ValueError as exc:
        return {
            "statusCode": 400,
            "headers": cors_headers(),
            "body": json.dumps({"error": str(exc)}),
        }

    # A leading empty statement ("; SELECT ...") is dropped here; db.run_statement refuses it.
    sql = body.get("sql") or body.get("query") or ""
    if not isinstance(sql, str):
        return {"statusCode": 400, "headers": cors_headers(),
                "body": json.dumps({"error": "SQL statement must be text"})}
    sql = sql.lstrip("; \t\r\n").rstrip()
    if not sql:
        return {
            "statusCode": 400,
            "headers": cors_headers(),
            "body": json.dumps({"error": "SQL statement is required"}),
        }

    # ตรวจสอบความปลอดภัยตาม Guardrails
    if DISALLOWED_PATTERN.search(sql):
        record_query_history(
            user_id,
            sql,
            0,
            "BLOCKED",
            0,
            "Security check failed: Operation not permitted in playground sandbox",
        )
        return {
            "statusCode": 403,
            "headers": cors_headers(),
            "body": json.dumps({
                "status": "error",
                "error": "Security check failed: Operation not permitted in playground sandbox",
            }),
        }

    want_explain = bool(body.get("explain", False))
    explain_data = None
    conn = None

    try:
        conn = db.user_conn(user_id)
        start_time = time.perf_counter()
        deadline = db.statement_deadline()  # one budget for every statement of this request

        # ถ้าต้องการ Visual EXPLAIN และเป็นคำสั่งอ่านข้อมูล (SELECT / WITH)
        first_word = statement_keyword(sql)
        if want_explain and first_word in ("SELECT", "WITH"):
            try:
                # Plan only. ANALYZE would execute the statement here and again below.
                db.limit_statement(conn, deadline)
                explain_rows = db.run_single_statement(conn, f"EXPLAIN (FORMAT JSON) {sql}")
                if explain_rows and len(explain_rows) > 0 and len(explain_rows[0]) > 0:
                    explain_data = explain_rows[0][0]
            except Exception as e:
                logger.warning("EXPLAIN failed: %s", e)

        # รันคำสั่ง SQL จริง: คำสั่งอ่านข้อมูลดึงผ่าน cursor ไม่เกิน MAX_ROWS + 1 แถว
        limited = db.run_read_query(conn, sql, MAX_ROWS + 1, deadline) if first_word in READ_COMMANDS else None
        rows_affected = None
        received_rows = None
        if limited is not None:
            rows, columns = limited
        else:
            rows, received_rows = db.run_bounded_statement(
                conn, sql, deadline, MAX_ROWS, MAX_RESULT_BYTES,
                lambda row: len(result_json(row)),
            )
            # ตรวจสอบชื่อคอลัมน์จาก Context (กรณี SELECT หรือ RETURNING)
            columns = [c["name"] for c in conn.columns] if conn.columns else []
            if rows is None and isinstance(conn.row_count, int) and conn.row_count >= 0:
                rows_affected = conn.row_count  # INSERT/UPDATE/DELETE; DDL has no count (-1)
        duration_ms = round((time.perf_counter() - start_time) * 1000, 2)

        rows = rows or []
        total_rows = len(rows) if received_rows is None else received_rows
        truncated = total_rows > MAX_ROWS or total_rows > len(rows)
        if truncated:
            rows = rows[:MAX_ROWS]
            if limited is not None:
                total_rows = None  # the cursor stopped at the limit, so the real total is unknown
        fitting = rows_that_fit(rows, MAX_RESULT_BYTES)
        if fitting < len(rows):
            rows = rows[:fitting]  # wide rows: fewer than MAX_ROWS, and none if the first is too big
            truncated = True

        # บันทึกประวัติการรันคำสั่งลงใน DynamoDB
        if rows_affected is not None:
            history_rows = rows_affected
        else:
            history_rows = len(rows) if total_rows is None else total_rows
        record_query_history(
            user_id, sql, duration_ms, "SUCCESS", total_rows=history_rows
        )

        response_payload = {
            "status": "success",
            "command": first_word,
            "columns": columns,
            "rows": rows,
            "row_count": len(rows),
            "total_rows": total_rows,
            "truncated": truncated,
            "rows_affected": rows_affected,
            "execution_time_ms": duration_ms,
            "schema": db.WORKSPACE_SCHEMA,
        }

        if explain_data is not None:
            response_payload["explain"] = explain_data

        return {
            "statusCode": 200,
            "headers": cors_headers(),
            "body": result_json(response_payload),
        }

    except DatabaseError as exc:
        err_info = exc.args[0] if exc.args and isinstance(exc.args[0], dict) else {}
        err_code = err_info.get("C", "")
        err_msg = err_info.get("M", str(exc))

        record_query_history(
            user_id, sql, 0, "ERROR", 0, error_msg=err_msg
        )

        # ตรวจสอบกรณี Statement Timeout (PostgreSQL Error Code 57014)
        if err_code == "57014":
            return {
                "statusCode": 408,
                "headers": cors_headers(),
                "body": json.dumps({
                    "status": "error",
                    "error": "Query execution cancelled: 10s statement timeout exceeded",
                    "code": err_code,
                }),
            }

        return {
            "statusCode": 400,
            "headers": cors_headers(),
            "body": json.dumps({
                "status": "error",
                "error": err_msg,
                "code": err_code,
                "position": err_info.get("P"),
                "detail": err_info.get("D"),
                "hint": err_info.get("H"),
            }),
        }

    except Exception as exc:
        logger.exception("Unexpected error executing query for user %s", user_id)
        # The history is shown to the user too, so it gets the same text as the response.
        record_query_history(
            user_id, sql, 0, "ERROR", 0, error_msg=internal_error(context)
        )
        return {
            "statusCode": 500,
            "headers": cors_headers(),
            "body": json.dumps({"status": "error", "error": internal_error(context)}),
        }

    finally:
        if conn is not None:
            conn.close()
