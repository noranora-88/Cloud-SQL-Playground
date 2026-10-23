"""Bounded administration; never expose credentials or query contents."""
import base64
import json
import logging
import os
import re
import time
import uuid
from decimal import Decimal

import boto3
from botocore.exceptions import ClientError

from lambdas.shared.auth_utils import decode_jwt, validate_user_id, hash_password
from lambdas.shared.response import err, internal_error, ok, json_object

logger = logging.getLogger(__name__)
_tables = None
USER_FIELDS = ("email", "user_id", "role", "enabled", "status", "created_at")
PLAYGROUND_FIELDS = ("user_id", "database_name", "schema_name", "status", "created_at", "last_active_at")


def tables():
    global _tables
    if _tables is None:
        dynamodb = boto3.resource("dynamodb")
        _tables = (dynamodb.Table(os.environ["USERS_TABLE"]),
                   dynamodb.Table(os.environ["PLAYGROUNDS_TABLE"]))
    return _tables


def verified_identity(event):
    headers = {str(k).lower(): v for k, v in (event.get("headers") or {}).items()}
    header = headers.get("authorization", "")
    if not isinstance(header, str) or not header.lower().startswith("bearer "):
        raise PermissionError
    try:
        identity = decode_jwt(header[7:].strip())
        validate_user_id(identity["sub"])
        if not isinstance(identity["email"], str) or not identity["email"]:
            raise ValueError
        return identity
    except Exception as exc:
        raise PermissionError from exc


def pagination(event, key):
    params = event.get("queryStringParameters") or {}
    limit = int(params.get("limit", "25"))
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    args = {"Limit": limit}
    cursor = params.get("cursor")
    if cursor:
        try:
            if not isinstance(cursor, str) or len(cursor) > 2048:
                raise ValueError
            raw = base64.b64decode(cursor + "=" * (-len(cursor) % 4), altchars=b"-_", validate=True)
            start = json.loads(raw)
            if not isinstance(start, dict) or set(start) != {key}:
                raise ValueError
            if not isinstance(start[key], str) or not 1 <= len(start[key]) <= 512:
                raise ValueError
        except (ValueError, TypeError, UnicodeError) as exc:
            raise ValueError("Invalid pagination cursor") from exc
        args["ExclusiveStartKey"] = start
    return args


def public_item(item, fields):
    # Ignore nested values even if a stored record does not match the expected schema.
    return {k: (int(v) if v == int(v) else float(v)) if isinstance(v, Decimal) else v
            for k, v in item.items() if k in fields and isinstance(v, (str, bool, int, float, Decimal))}


def create_user(event, users, actor):
    try:
        body = json_object(event)
        if set(body) != {"email", "password"}:
            raise ValueError("กรอกเฉพาะอีเมลและรหัสผ่าน ผู้ใช้ใหม่เป็น Student เท่านั้น")
        email, password = body["email"], body["password"]
        if not isinstance(email, str):
            raise ValueError("รูปแบบอีเมลไม่ถูกต้อง")
        email = email.strip().lower()
        if (len(email) > 254 or not re.fullmatch(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+", email)
                or len(email.split("@")[0]) > 64 or email.startswith(".") or ".." in email or ".@" in email):
            raise ValueError("รูปแบบอีเมลไม่ถูกต้อง")
        if not isinstance(password, str) or not 8 <= len(password) <= 128 or not password.strip():
            raise ValueError("รหัสผ่านต้องมีความยาว 8–128 ตัวอักษร")
    except ValueError as exc:
        return err(400, "BAD_REQUEST", str(exc))
    password_hash, salt = hash_password(password)
    item = {"email": email, "user_id": uuid.uuid4().hex[:12], "role": "student", "enabled": True,
            "status": "ACTIVE", "created_at": int(time.time()), "password_hash": password_hash, "salt": salt}
    try:
        users.put_item(Item=item, ConditionExpression="attribute_not_exists(email)")
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return err(409, "USER_EXISTS", "อีเมลนี้มีบัญชีอยู่แล้ว")
        raise
    logger.info("Admin user created actor=%s target=%s", actor["sub"], item["user_id"])
    return ok({"user": public_item(item, USER_FIELDS)}, status=201)


def handler(event, context):
    try:
        identity = verified_identity(event)
    except PermissionError:
        return err(401, "UNAUTHORIZED", "กรุณาเข้าสู่ระบบ")
    try:
        users, playgrounds = tables()
        account = users.get_item(Key={"email": identity["email"]}, ConsistentRead=True).get("Item")
        if (not account or account.get("user_id") != identity["sub"] or account.get("role") != "admin"
                or account.get("enabled") is False or account.get("status", "").upper() == "DISABLED"):
            return err(403, "FORBIDDEN", "หน้านี้สำหรับผู้ดูแลระบบเท่านั้น")
        path = event.get("rawPath", event.get("path", ""))
        method = (event.get("requestContext") or {}).get("http", {}).get("method") or event.get("httpMethod", "GET")
        if path not in ("/admin/users", "/admin/playgrounds"):
            return err(404, "NOT_FOUND", "ไม่พบข้อมูลที่ร้องขอ")
        if path == "/admin/users" and method == "POST":
            return create_user(event, users, identity)
        if method != "GET":
            return err(405, "METHOD_NOT_ALLOWED", "ไม่รองรับคำสั่งนี้")
        is_users = path == "/admin/users"
        key, fields = ("email", USER_FIELDS) if is_users else ("user_id", PLAYGROUND_FIELDS)
        try:
            args = pagination(event, key)
        except (ValueError, TypeError):
            return err(400, "BAD_REQUEST", "Invalid pagination parameters")
        args["ProjectionExpression"] = ", ".join(f"#f{i}" for i in range(len(fields)))
        args["ExpressionAttributeNames"] = {f"#f{i}": f for i, f in enumerate(fields)}
        page = (users if is_users else playgrounds).scan(**args)
        items = []
        for item in page.get("Items", []):
            if not is_users:
                try:
                    validate_user_id(item.get("user_id"))
                except ValueError:
                    continue  # Share records live in the same table, but are not playgrounds.
            items.append(public_item(item, fields))
        last_key = page.get("LastEvaluatedKey")
        cursor = base64.urlsafe_b64encode(json.dumps(last_key).encode()).decode() if last_key else None
        return ok({"items": items, "next_cursor": cursor})
    except Exception:
        logger.exception("Admin request failed")
        return err(500, "INTERNAL_ERROR", internal_error(context))
