"""API Gateway HTTP API handler for email/password login."""

import json
import logging
import os

import boto3

try:
    from shared.auth_utils import issue_jwt, verify_password
    from shared.response import err, internal_error, ok
except ModuleNotFoundError:  # Supports running tests from the repository root.
    from lambdas.shared.auth_utils import issue_jwt, verify_password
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
        if not user or not verify_password(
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
            }
        )
    except Exception:
        logger.exception("Login could not complete")
        return err(500, "INTERNAL_ERROR", internal_error(context))
