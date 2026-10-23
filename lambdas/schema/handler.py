"""Schema Metadata Handler for fetching tables, columns, types, and relations for ER Diagrams."""

import json
import logging
import os
from lambdas.shared import db
from lambdas.shared.response import internal_error
from lambdas.dataset import shared_samples

logger = logging.getLogger(__name__)

def cors_headers():
    return {
        "Content-Type": "application/json",
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "Content-Type,Authorization,X-User-Id",
        "Access-Control-Allow-Methods": "GET,OPTIONS",
    }


def extract_user_id(event):
    # 1. จาก Authorizer Context
    jwt_claims = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("jwt", {})
        .get("claims", {})
    )
    if jwt_claims.get("sub") or jwt_claims.get("username"):
        return jwt_claims.get("sub") or jwt_claims.get("username")

    authorizer_ctx = event.get("requestContext", {}).get("authorizer", {}).get("lambda", {})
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


def lambda_handler(event, context):
    http_method = (
        event.get("requestContext", {}).get("http", {}).get("method")
        or event.get("httpMethod", "GET")
    ).upper()

    if http_method == "OPTIONS":
        return {"statusCode": 200, "headers": cors_headers(), "body": ""}

    if http_method != "GET":
        return {
            "statusCode": 405,
            "headers": cors_headers(),
            "body": json.dumps({"error": f"Method {http_method} not allowed"}),
        }

    user_id = extract_user_id(event)
    if not user_id:
        return {
            "statusCode": 401,
            "headers": cors_headers(),
            "body": json.dumps({"error": "Unauthorized: Missing or invalid authentication token"}),
        }

    try:
        db.validate_user_id(user_id)
    except ValueError as e:
        return {
            "statusCode": 400,
            "headers": cors_headers(),
            "body": json.dumps({"error": str(e)}),
        }

    schema_name = db.WORKSPACE_SCHEMA

    # ดึงข้อมูล Metadata จาก PostgreSQL
    conn = None
    try:
        conn = db.user_conn(user_id)
        # 1. ดึงข้อมูลตารางและคอลัมน์ทั้งหมดใน Schema ของผู้ใช้
        col_query = f"""
            SELECT 
                c.table_name,
                c.column_name,
                c.data_type,
                c.is_nullable,
                c.column_default,
                EXISTS (
                    SELECT 1 FROM pg_constraint pk
                    WHERE pk.conrelid = relation.oid AND pk.contype = 'p'
                      AND attribute.attnum = ANY(pk.conkey)
                ) AS is_pk
            FROM information_schema.columns c
            JOIN pg_namespace namespace ON namespace.nspname = c.table_schema
            JOIN pg_class relation ON relation.relnamespace = namespace.oid AND relation.relname = c.table_name
            JOIN pg_attribute attribute ON attribute.attrelid = relation.oid AND attribute.attname = c.column_name
            WHERE c.table_schema = '{schema_name}'
            ORDER BY c.table_name, c.ordinal_position;
        """
        col_rows = conn.run(col_query)

        # 2. ดึงความสัมพันธ์ Foreign Keys สำหรับวาดเส้นเชื่อมใน ER Diagram
        fk_query = f"""
            SELECT
                source.relname AS from_table,
                source_column.attname AS from_column,
                target.relname AS to_table,
                target_column.attname AS to_column,
                constraint_row.conname,
                target_namespace.nspname AS to_schema
            FROM pg_constraint constraint_row
            JOIN pg_class source ON source.oid = constraint_row.conrelid
            JOIN pg_namespace namespace ON namespace.oid = source.relnamespace
            JOIN pg_class target ON target.oid = constraint_row.confrelid
            JOIN pg_namespace target_namespace ON target_namespace.oid = target.relnamespace
            JOIN LATERAL unnest(constraint_row.conkey, constraint_row.confkey)
                WITH ORDINALITY AS key_columns(from_number, to_number, position) ON true
            JOIN pg_attribute source_column
                ON source_column.attrelid = source.oid AND source_column.attnum = key_columns.from_number
            JOIN pg_attribute target_column
                ON target_column.attrelid = target.oid AND target_column.attnum = key_columns.to_number
            WHERE constraint_row.contype = 'f' AND namespace.nspname = '{schema_name}'
            ORDER BY source.relname, constraint_row.oid, key_columns.position;
        """
        fk_rows = conn.run(fk_query)

        # จัดกลุ่มตารางและคอลัมน์
        tables_dict = {}
        for row in col_rows:
            table_name, col_name, data_type, is_nullable, col_default, is_pk = row
            if table_name not in tables_dict:
                tables_dict[table_name] = {
                    "name": table_name,
                    "schema": schema_name,
                    "table_name": table_name,
                    "columns": [],
                }
            tables_dict[table_name]["columns"].append({
                "name": col_name,
                "type": data_type,
                "nullable": True if str(is_nullable).upper() == "YES" else False,
                "default": col_default,
                "is_primary_key": bool(is_pk),
            })

        relationships = []
        for fk in fk_rows:
            from_table, from_col, to_table, to_col, constraint, to_schema = fk
            relationships.append({
                "from_table": from_table,
                "from_schema": schema_name,
                "from_table_name": from_table,
                "from_column": from_col,
                "to_table": to_table,
                "to_schema": to_schema,
                "to_table_name": to_table,
                "to_column": to_col,
                "constraint_name": constraint,
            })

        shared_tables, shared_relationships = shared_samples.metadata(conn)
        result = {
            "schema": schema_name,
            "user_id": user_id,
            "tables": list(tables_dict.values()) + shared_tables,
            "relationships": relationships + shared_relationships,
            "total_tables": len(tables_dict) + len(shared_tables),
        }

        return {
            "statusCode": 200,
            "headers": cors_headers(),
            "body": json.dumps(result),
        }

    except Exception:
        logger.exception("Could not read schema metadata for user %s", user_id)
        return {
            "statusCode": 500,
            "headers": cors_headers(),
            "body": json.dumps({"error": f"Failed to retrieve schema metadata: {internal_error(context)}"}),
        }
    finally:
        if conn is not None:
            conn.close()
