"""API Gateway HTTP API handler for email/password login."""

import json
import logging
import os
import time

import boto3

try:
    from shared.auth_utils import decode_jwt, issue_jwt, verify_password
    from shared.response import err, internal_error, ok
except ModuleNotFoundError:  # Supports running tests from the repository root.
    from lambdas.shared.auth_utils import decode_jwt, issue_jwt, verify_password
    from lambdas.shared.response import err, internal_error, ok


logger = logging.getLogger(__name__)

_table = None


def users_table():
    """Return the configured DynamoDB table, caching the lightweight handle."""
    global _table
    if _table is None:
        table_name = os.environ["USERS_TABLE"]
        _table = boto3.resource("dynamodb").Table(table_name)
    return _table


def handler(event, context):
    """Validate credentials and return a signed JWT for a known user."""
    http_method = (
        (event.get("requestContext") or {}).get("http", {}).get("method")
        or event.get("httpMethod")
    )
    if http_method == "OPTIONS":
        return ok({})
    if event.get("rawPath", event.get("path")) == "/auth/renew":
        if http_method != "POST":
            return err(405, "METHOD_NOT_ALLOWED", "Use POST for renewal")
        return renew(event, context)

    try:
        body = json.loads(event.get("body") or "{}")
        email = body["email"].strip().lower()
        password = body["password"]
        if not email or not isinstance(password, str) or not password:
            raise ValueError
    except (TypeError, ValueError, KeyError, AttributeError):
        return err(400, "BAD_REQUEST", "email and password are required")

    try:
        user = users_table().get_item(Key={"email": email}).get("Item")
        if not user or user.get("disabled") or not verify_password(
            password, user["salt"], user["password_hash"]
        ):
            return err(401, "UNAUTHORIZED", "Incorrect email or password")

        token, expires_at = issue_jwt(user)
        return ok(
            {
                "token": token,
                "role": user["role"],
                "user_id": user["user_id"],
                "expires_at": expires_at,
                "server_time": int(time.time()),
                "session_expires_at": expires_at - 7200 + 86400,
            }
        )
    except Exception:
        logger.exception("Login could not complete")
        return err(500, "INTERNAL_ERROR", internal_error(context))


def renew(event, context):
    """Explicit continuation only: valid JWT, current account, final five minutes.

    Every new token retains the two-hour lifetime. No expired-token grace, refresh
    credential, automatic renewal or identity supplied by the request body.
    """
    headers = {str(k).lower(): v for k, v in (event.get("headers") or {}).items()}
    header = headers.get("authorization", "")
    try:
        if not isinstance(header, str) or not header.lower().startswith("bearer "):
            raise ValueError("Missing Bearer token")
        token = header[7:].strip()
        claims = decode_jwt(token)
    except Exception:
        return err(401, "UNAUTHORIZED", "Sign in again to continue")
    try:
        user = users_table().get_item(Key={"email": claims["email"]}, ConsistentRead=True).get("Item")
        if not user or user.get("user_id") != claims["sub"] or user.get("disabled"):
            return err(401, "UNAUTHORIZED", "Sign in again to continue")
        now = int(time.time())
        started = claims.get("auth_started_at", claims["iat"])
        cap = started + 86400
        if claims["exp"] <= now or cap <= now or claims["exp"] == cap:
            return err(401, "UNAUTHORIZED", "Sign in again to continue")
        if claims["exp"] - now > 300:
            return ok({"token": token, "user_id": claims["sub"], "role": claims["role"],
                       "expires_at": claims["exp"], "server_time": now, "session_expires_at": cap})
        token, expires_at = issue_jwt(user, auth_started_at=started)
        return ok({"token": token, "user_id": user["user_id"], "role": user["role"],
                   "expires_at": expires_at, "server_time": int(time.time()), "session_expires_at": cap})
    except Exception:
        logger.exception("Explicit authentication renewal could not complete")
        return err(500, "INTERNAL_ERROR", internal_error(context))
