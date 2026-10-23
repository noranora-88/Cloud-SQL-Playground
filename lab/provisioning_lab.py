"""Lab-only direct invocation. Do not attach this handler to API Gateway."""

import json
import logging
import os

import boto3
from botocore.exceptions import ClientError

from lambdas.provisioning.app import get_playground_record, provision_aws_database
from lambdas.shared import db

logger = logging.getLogger(__name__)


def response(status_code, payload):
    return {"statusCode": status_code, "body": json.dumps(payload)}


def lambda_handler(event, context):
    action = event.get("action") if isinstance(event, dict) else None
    if action not in ("create", "verify", "cleanup"):
        return response(400, {"error": "action must be create, verify, or cleanup"})

    user_id = event.get("user_id")
    try:
        db.validate_user_id(user_id)
    except ValueError as exc:
        return response(400, {"error": str(exc)})

    if not user_id.startswith("f00d"):
        return response(400, {"error": "use a dedicated f00d test ID"})

    if action == "cleanup" and event.get("confirm") != f"DELETE {user_id}":
        return response(400, {"error": "confirm must match DELETE <user_id>"})

    missing = [
        name for name in ("DB_HOST", "DB_SECRET_NAME", "PLAYGROUNDS_TABLE")
        if not os.environ.get(name)
    ]
    if missing:
        return response(500, {"error": "missing configuration", "names": missing})

    if action == "cleanup":
        stage = "drop_db"
        try:
            db.drop_playground(user_id)

            stage = "delete_secret"
            try:
                db.delete_user_secret(f"sqlpg/pg/{user_id}")
            except ClientError as exc:
                if exc.response.get("Error", {}).get("Code") != "ResourceNotFoundException":
                    raise

            stage = "delete_record"
            boto3.resource("dynamodb").Table(
                os.environ["PLAYGROUNDS_TABLE"]
            ).delete_item(Key={"user_id": user_id})
            return response(200, {"status": "cleaned", "user_id": user_id})
        except Exception as exc:
            logger.exception("Lab cleanup failed at %s", stage)
            return response(500, {"stage": stage, "error_type": type(exc).__name__})

    if action == "verify":
        stage = "get_record"
        conn = None
        try:
            item = get_playground_record(user_id)
            if item is None or item.get("status") != "ACTIVE":
                return response(404, {"error": "active test playground not found"})

            stage = "user_sql"
            conn = db.user_conn(user_id)
            row = conn.run(
                "SELECT current_user, current_schema(), "
                "current_setting('statement_timeout'), current_database()"
            )[0]
            expected_role = db.tenant_name(user_id)
            expected_schema = db.WORKSPACE_SCHEMA
            if row[0] != expected_role or row[1] != expected_schema or row[3] != expected_role:
                return response(409, {
                    "error": "playground identity mismatch",
                    "expected_role": expected_role,
                    "actual_role": row[0],
                    "expected_schema": expected_schema,
                    "actual_schema": row[1],
                    "expected_database": expected_role,
                    "actual_database": row[3],
                })
            return response(200, {
                "status": item["status"],
                "user_id": user_id,
                "db_role": row[0],
                "database_name": row[3],
                "current_schema": row[1],
                "statement_timeout": row[2],
            })
        except Exception as exc:
            logger.exception("Lab verification failed at %s", stage)
            return response(500, {
                "stage": stage,
                "error_type": type(exc).__name__,
            })
        finally:
            if conn is not None:
                conn.close()

    stage = "check_existing"
    try:
        if get_playground_record(user_id) is not None:
            return response(409, {"error": "test playground already exists"})

        stage = "provision"
        item = provision_aws_database(user_id)
        return response(201, {
            "status": item["status"],
            "user_id": item["user_id"],
            "database_name": item["database_name"],
            "schema_name": item["schema_name"],
            "db_role": item["db_role"],
        })
    except Exception as exc:
        logger.exception("Lab provisioning failed at %s", stage)
        return response(500, {"stage": stage, "error_type": type(exc).__name__})
