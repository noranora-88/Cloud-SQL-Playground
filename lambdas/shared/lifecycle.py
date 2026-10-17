"""Coordinate the API router and scheduled cleanup using per-session leases."""

import logging
import os
import time
import uuid
from contextlib import contextmanager

import boto3
from botocore.exceptions import ClientError

from lambdas.shared import db

logger = logging.getLogger(__name__)


class SessionUnavailable(Exception):
    pass


class SessionMissing(SessionUnavailable):
    """The user has no playground record at all, as opposed to one that is busy or being deleted."""


def table():
    return boto3.resource("dynamodb", region_name=db.AWS_REGION).Table(
        os.environ["PLAYGROUNDS_TABLE"]
    )


def conditional_failure(exc):
    return isinstance(exc, ClientError) and exc.response["Error"]["Code"] == "ConditionalCheckFailedException"


@contextmanager
def session_lease(user_id, seconds, *, touch=False, allow_missing=False):
    """Lease outlives the Lambda invocation, including hard timeouts.

    # ponytail: serializes requests per user; use reader leases if contention matters.
    Every deployed handler must enter through app.lambda_handler.
    """
    db.validate_user_id(user_id)
    sessions = table()
    token = uuid.uuid4().hex
    now = int(time.time())
    values = {":active": "ACTIVE", ":token": token, ":until": now + seconds,
              ":now": now}
    update = "SET lease_token = :token, lease_until = :until"
    if touch:
        update += ", last_active_at = :now"
    try:
        sessions.update_item(
            Key={"user_id": user_id},
            UpdateExpression=update + " REMOVE #ttl",
            ConditionExpression="#s = :active AND (attribute_not_exists(lease_until) OR lease_until < :now)",
            ExpressionAttributeNames={"#s": "status", "#ttl": "ttl"},
            ExpressionAttributeValues=values,
        )
    except ClientError as exc:
        if not conditional_failure(exc):
            raise
        item = sessions.get_item(Key={"user_id": user_id}, ConsistentRead=True).get("Item")
        # No playground yet, or one that POST /session is still creating: the session handler
        # decides. It holds its own reservation on the record while it creates (status CREATING).
        if allow_missing and (not item or item.get("status") == "CREATING"):
            yield
            return
        if not item:
            raise SessionMissing("No active playground found") from exc
        raise SessionUnavailable("Playground unavailable or busy; retry shortly") from exc
    try:
        yield
    finally:
        # Deletion may have removed the item. Never recreate it on release.
        try:
            sessions.update_item(
                Key={"user_id": user_id},
                UpdateExpression=("SET last_active_at = :now " if touch else "")
                + "REMOVE lease_token, lease_until",
                ConditionExpression="lease_token = :token AND #s = :active",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":token": token, ":active": "ACTIVE",
                                           **({":now": int(time.time())} if touch else {})},
            )
        except ClientError as exc:
            if not conditional_failure(exc):
                logger.exception("session lease release failed for %s", user_id)


def purge_resources(user_id):
    """Stop on failure; metadata must remain until DB and secret are gone."""
    db.validate_user_id(user_id)
    db.drop_playground(user_id)
    try:
        db.delete_user_secret(f"sqlpg/pg/{user_id}")
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ResourceNotFoundException":
            raise
