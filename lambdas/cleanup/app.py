"""Scheduled idle cleanup; separate Lambda, never an HTTP router action."""

import json
import logging
import os
import time
import uuid

from boto3.dynamodb.conditions import Attr

from lambdas.shared import db, lifecycle

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def handler(event, context):
    if event.get("requestContext") or event.get("httpMethod") or event.get("rawPath"):
        raise ValueError("Cleanup does not accept HTTP events")
    idle = int(os.environ.get("IDLE_MINUTES", "30"))
    if idle < 1:
        raise ValueError("IDLE_MINUTES must be positive")
    dry_run = os.environ.get("DRY_RUN", "true").lower() == "true"
    sessions = lifecycle.table()
    ttl = sessions.meta.client.describe_time_to_live(TableName=sessions.name)["TimeToLiveDescription"]
    if ttl.get("TimeToLiveStatus") != "DISABLED":
        raise RuntimeError("Disable DynamoDB TTL before cleanup; it can erase retry records")
    cutoff = int(time.time()) - idle * 60
    # A CREATING record whose reservation ran out belongs to a POST /session that died. Its secret,
    # and perhaps its tenant database and role, exist, and the user may never come back to finish it.
    scan = {"FilterExpression": (Attr("status").eq("ACTIVE") & Attr("last_active_at").lt(cutoff))
            | Attr("status").eq("DELETING")
            | (Attr("status").eq("CREATING") & Attr("create_until").lt(int(time.time())))}
    result = {"dry_run": dry_run, "cutoff": cutoff, "candidates": [],
              "deleted": [], "skipped": [], "failed": [], "deferred": False}
    # ponytail: full table scan suits this 100-student lab; add an expiry GSI at scale.
    while True:
        page = sessions.scan(**scan)
        for item in page.get("Items", []):
            if context.get_remaining_time_in_millis() < 20000:
                result["deferred"] = True
                break
            uid = item.get("user_id")
            token = uuid.uuid4().hex
            try:
                db.validate_user_id(uid)
                now = int(time.time())
                if int(item.get("lease_until", 0)) >= now:
                    result["skipped"].append(uid)
                    continue
                result["candidates"].append(uid)
                if dry_run:
                    continue
                sessions.update_item(
                    Key={"user_id": uid},
                    UpdateExpression="SET #s = :deleting, lease_token = :token, lease_until = :until REMOVE #ttl",
                    ConditionExpression="((#s = :active AND last_active_at < :cutoff) OR #s = :deleting "
                    "OR (#s = :creating AND create_until < :now)) "
                    "AND (attribute_not_exists(lease_until) OR lease_until < :now)",
                    ExpressionAttributeNames={"#s": "status", "#ttl": "ttl"},
                    ExpressionAttributeValues={":active": "ACTIVE", ":deleting": "DELETING", ":creating": "CREATING",
                        ":cutoff": cutoff, ":now": now, ":token": token,
                        ":until": now + context.get_remaining_time_in_millis() // 1000 + 30},
                )
                lifecycle.purge_resources(uid)
                sessions.delete_item(
                    Key={"user_id": uid},
                    ConditionExpression="#s = :deleting AND lease_token = :token",
                    ExpressionAttributeNames={"#s": "status"},
                    ExpressionAttributeValues={":deleting": "DELETING", ":token": token},
                )
                result["deleted"].append(uid)
                logger.info("cleanup deleted user_id=%s", uid)
            except Exception as exc:
                if lifecycle.conditional_failure(exc):
                    result["skipped"].append(uid)
                else:
                    result["failed"].append(uid)
                    # Keep DELETING + lease after any failure. A future invocation retries.
                    logger.exception("cleanup failed user_id=%s", uid)
        if result["deferred"] or not page.get("LastEvaluatedKey"):
            break
        scan["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    logger.info("cleanup done: %s", json.dumps(result))
    if result["failed"]:
        raise RuntimeError(f"Cleanup failed for {len(result['failed'])} session(s); see logs")
    return result
