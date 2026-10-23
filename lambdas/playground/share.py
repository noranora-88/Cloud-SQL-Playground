"""Playground Sharing Handler for sharing SQL scripts and snapshots via DynamoDB."""

import json
import logging
import os
import secrets
import time

import boto3
from botocore.exceptions import ClientError
from lambdas.shared import db
from lambdas.shared.response import json_object

logger = logging.getLogger(__name__)


def cors_headers():
    return {
        "Content-Type": "application/json",
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "Content-Type,Authorization,X-User-Id",
        "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
    }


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


def get_playgrounds_table():
    table_name = os.environ.get("PLAYGROUNDS_TABLE", "sqlpg-playgrounds")
    return boto3.resource("dynamodb", region_name="us-east-1").Table(table_name)


def handle_share_create(event):
    """POST /api/playground/share - บันทึก Snapshot และสร้าง Share ID"""
    user_id = extract_user_id(event)
    if not user_id:
        return {
            "statusCode": 401,
            "headers": cors_headers(),
            "body": json.dumps({"error": "Unauthorized: user_id is required"}),
        }

    try:
        body = json_object(event)
    except ValueError as exc:
        return {
            "statusCode": 400,
            "headers": cors_headers(),
            "body": json.dumps({"error": str(exc)}),
        }

    sql = body.get("sql") or body.get("query") or ""
    if not isinstance(sql, str):
        return {"statusCode": 400, "headers": cors_headers(),
                "body": json.dumps({"error": "SQL statement must be text"})}
    sql = sql.strip()
    if not sql:
        return {
            "statusCode": 400,
            "headers": cors_headers(),
            "body": json.dumps({"error": "SQL statement is required to share"}),
        }

    dataset_id = body.get("dataset_id", "default")
    title = body.get("title", "Untitled Playground")
    description = body.get("description", "")
    if any(not isinstance(value, str) for value in (dataset_id, title, description)):
        return {"statusCode": 400, "headers": cors_headers(),
                "body": json.dumps({"error": "dataset_id, title and description must be text"})}

    # สร้าง Share ID ขนาด 8 ตัวอักษรที่ไม่ซ้ำกัน
    share_id = secrets.token_hex(4)  # เช่น "a1b2c3d4"
    now = int(time.time())

    # บันทึกลง DynamoDB ตาราง sqlpg-playgrounds ด้วย Single-Table Design pattern
    table = get_playgrounds_table()
    item = {
        "user_id": f"share#{share_id}",  # Partition Key
        "share_id": share_id,
        "type": "PLAYGROUND_SHARE",
        "created_by": user_id,
        "sql": sql,
        "dataset_id": dataset_id,
        "title": title,
        "description": description,
        "created_at": now,
        "schema_source": db.tenant_name(user_id),
    }

    try:
        table.put_item(
            Item=item,
            ConditionExpression="attribute_not_exists(user_id)",
        )
    except ClientError as exc:
        logger.exception("Failed to store share record: %s", exc)
        return {
            "statusCode": 500,
            "headers": cors_headers(),
            "body": json.dumps({"error": "Failed to create share link"}),
        }

    api_domain = event.get("requestContext", {}).get("domainName") or "68wnttcz0k.execute-api.us-east-1.amazonaws.com"
    share_url = f"https://{api_domain}/api/playground/share?id={share_id}"

    return {
        "statusCode": 201,
        "headers": cors_headers(),
        "body": json.dumps({
            "status": "success",
            "share_id": share_id,
            "share_url": share_url,
            "created_by": user_id,
            "title": title,
            "dataset_id": dataset_id,
            "created_at": now,
        }),
    }


def handle_share_get(event):
    """GET /api/playground/share?id=xxx - ดึงคำสั่ง SQL และ Snapshot ที่แชร์ไว้ (Public)"""
    params = event.get("queryStringParameters") or {}
    share_id = params.get("id") or params.get("share_id")

    if not share_id:
        return {
            "statusCode": 400,
            "headers": cors_headers(),
            "body": json.dumps({"error": "Query parameter 'id' is required"}),
        }

    table = get_playgrounds_table()
    try:
        response = table.get_item(Key={"user_id": f"share#{share_id}"})
        item = response.get("Item")
    except ClientError as exc:
        logger.exception("Failed to get shared playground %s: %s", share_id, exc)
        return {
            "statusCode": 500,
            "headers": cors_headers(),
            "body": json.dumps({"error": "Failed to fetch shared playground"}),
        }

    if not item:
        return {
            "statusCode": 404,
            "headers": cors_headers(),
            "body": json.dumps({"error": f"Shared playground '{share_id}' not found"}),
        }

    return {
        "statusCode": 200,
        "headers": cors_headers(),
        "body": json.dumps({
            "status": "success",
            "share_id": item["share_id"],
            "title": item.get("title", ""),
            "description": item.get("description", ""),
            "sql": item.get("sql", ""),
            "dataset_id": item.get("dataset_id", "default"),
            "created_by": item.get("created_by", ""),
            "created_at": int(item.get("created_at", 0)),
        }),
    }


def lambda_handler(event, context):
    http_method = (
        event.get("requestContext", {}).get("http", {}).get("method")
        or event.get("httpMethod", "POST")
    ).upper()

    if http_method == "OPTIONS":
        return {"statusCode": 200, "headers": cors_headers(), "body": ""}

    if http_method == "POST":
        return handle_share_create(event)

    if http_method == "GET":
        return handle_share_get(event)

    return {
        "statusCode": 405,
        "headers": cors_headers(),
        "body": json.dumps({"error": f"Method {http_method} not allowed"}),
    }
