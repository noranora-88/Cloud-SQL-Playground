import logging
import secrets
import os
import time
import boto3

from lambdas.shared import db

logger = logging.getLogger(__name__)


def provision_aws_database(user_id):
    """Create a user's secret, database playground, and status record."""
    db.validate_user_id(user_id)
    existing = get_playground_record(user_id)
    if existing is not None:
        if existing.get("status") == "ACTIVE":
            return existing
        raise RuntimeError(
            f"playground already has status {existing.get('status')}"
        )
    password = secrets.token_urlsafe(24)

    secret_arn = db.create_user_secret(user_id, password)

    try:
        playground = db.create_playground(user_id, password=password)
        return save_playground_record(user_id, playground)
    except Exception:
        # A failed create can leave part of the tenant; drop_playground removes any part. A failed
        # drop is logged, and the secret is still deleted and the original error still raised.
        try:
            db.drop_playground(user_id)
        except Exception:
            logger.exception("could not roll back the partly created playground of %s", user_id)
        db.delete_user_secret(secret_arn)
        raise

def save_playground_record(user_id, playground):
    """Record a newly created playground."""
    db.validate_user_id(user_id)
    now = int(time.time())

    item = {
        "user_id": user_id,
        "database_name": playground["database_name"],
        "schema_name": playground["schema_name"],
        "db_role": playground["db_role"],
        "secret_name": f"sqlpg/pg/{user_id}",
        "status": "ACTIVE",
        "created_at": now,
        "last_active_at": now,
    }

    table = boto3.resource("dynamodb").Table(
        os.environ["PLAYGROUNDS_TABLE"]
    )
    table.put_item(
        Item=item,
        ConditionExpression="attribute_not_exists(user_id)",
    )
    return item

def get_playground_record(user_id):
    """Read a user's current playground record."""
    db.validate_user_id(user_id)
    table = boto3.resource("dynamodb").Table(
        os.environ["PLAYGROUNDS_TABLE"]
    )
    response = table.get_item(
        Key={"user_id": user_id},
        ConsistentRead=True,
    )
    return response.get("Item")

def get_active_playground(user_id):
    """Return an active playground, or None if unavailable."""
    item = get_playground_record(user_id)
    if item is None or item.get("status") != "ACTIVE":
        return None
    return item

def playground_view(item):
    """Select the playground fields returned to the client."""
    return {
        "schema_name": item["schema_name"],
        "status": item["status"],
        "created_at": int(item["created_at"]),
        "last_active_at": int(item["last_active_at"]),
        "idle_minutes": int(os.environ.get("IDLE_MINUTES", "30")),
    }

def handle_playground_action(user_id, method):
    """Run the playground action for an authenticated user."""
    if method == "GET":
        item = get_active_playground(user_id)
        return playground_view(item) if item is not None else None

    if method == "POST":
        item = provision_aws_database(user_id)
        return playground_view(item)

    raise ValueError(f"unsupported method: {method}")
