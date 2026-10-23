import json
import logging
import os
import secrets
import time
import uuid
import boto3
from lambdas.shared import db, lifecycle
from lambdas.shared.response import internal_error, json_object

logger = logging.getLogger(__name__)

# How long a CREATING record keeps other requests out. It must outlast the 15 s Router Lambda
# timeout; after it, the next POST /session takes the record over and finishes the creation.
CREATE_RESERVATION_SECONDS = 60

def cors_headers():
    return {
        "Content-Type": "application/json",
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "Content-Type,Authorization,X-User-Id",
        "Access-Control-Allow-Methods": "GET,POST,DELETE,OPTIONS"
    }

def extract_user_id(event):
    # 1. ลำดับแรก: ดึงจาก Authorizer Context (JWT Claims หรือ Lambda Simple Response)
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

def reserve_playground_record(user_id, token):
    """Mark the user's record as CREATING for this request; False if another request holds it.

    Two POST /session requests for a user with no playground both pass the Router's lease check,
    because there is no record to lease yet. Without this reservation both would write the secret
    and the role password, and the one that lost the final write would roll back by dropping the
    playground the other had just reported as ACTIVE.
    """
    now = int(time.time())
    try:
        lifecycle.table().put_item(
            Item={"user_id": user_id, "status": "CREATING", "created_at": now,
                  "create_token": token, "create_until": now + CREATE_RESERVATION_SECONDS},
            ConditionExpression="attribute_not_exists(user_id) OR (#s = :creating AND create_until < :now)",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":creating": "CREATING", ":now": now},
        )
    except Exception as exc:
        if lifecycle.conditional_failure(exc):
            return False
        raise
    return True


def release_playground_record(user_id, token):
    """Remove this request's CREATING record after a failed creation."""
    try:
        lifecycle.table().delete_item(
            Key={"user_id": user_id},
            ConditionExpression="#s = :creating AND create_token = :token",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":creating": "CREATING", ":token": token},
        )
    except Exception as exc:
        if not lifecycle.conditional_failure(exc):
            logger.exception("could not remove the CREATING record of %s", user_id)


def from_old_design(item):
    """True for an ACTIVE record made before each tenant had its own database (no database_name).

    Its secret names role r_<uid> and no database, so every request would fail. Such a record is
    treated as missing: POST /session removes what it points to and creates the playground again.
    """
    return bool(item) and item.get("status") == "ACTIVE" and not item.get("database_name")


def replace_old_design_playground(user_id):
    """Remove an old-design playground (schema, role, record) so it can be created again.

    The secret is kept: create_user_secret overwrites it, and Secrets Manager may refuse a name
    for a short while after it was deleted.
    """
    logger.warning("replacing the old-design playground of %s", user_id)
    db.drop_playground(user_id)  # also removes user_<uid> and r_<uid>
    lifecycle.table().delete_item(Key={"user_id": user_id})


def provision_aws_database(user_id):
    db.validate_user_id(user_id)
    existing = get_playground_record(user_id)
    if from_old_design(existing):
        replace_old_design_playground(user_id)
    elif existing is not None and existing.get("status") == "ACTIVE":
        return existing

    token = uuid.uuid4().hex
    if not reserve_playground_record(user_id, token):
        current = get_playground_record(user_id)
        if current is not None and current.get("status") == "ACTIVE":
            return current  # the other request finished first
        raise lifecycle.SessionUnavailable("Playground unavailable or busy; retry shortly")

    password = secrets.token_urlsafe(24)
    secret_arn = None
    try:
        secret_arn = db.create_user_secret(user_id, password)
        playground = db.create_playground(user_id, password=password)
        return save_playground_record(user_id, playground, token)
    except Exception as exc:
        if lifecycle.conditional_failure(exc):
            # The reservation ran out and another request took the record over. The database, role
            # and secret are that request's now, so nothing is rolled back here.
            raise lifecycle.SessionUnavailable("Playground unavailable or busy; retry shortly") from exc
        # create_playground cannot run in one transaction, so a failure can leave part of the
        # tenant (the role, or the database without its workspace). drop_playground removes any part.
        try:
            db.drop_playground(user_id)
        except Exception:
            logger.exception("could not roll back the partly created playground of %s", user_id)
        if secret_arn is not None:
            db.delete_user_secret(secret_arn)
        release_playground_record(user_id, token)
        raise

def delete_aws_playground(user_id):
    db.validate_user_id(user_id)
    lifecycle.purge_resources(user_id)
    lifecycle.table().delete_item(Key={"user_id": user_id})
    return ["schema_dropped", "secret_deleted", "dynamo_deleted"]

def save_playground_record(user_id, playground, token):
    """Replace this request's CREATING record with the ACTIVE one."""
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
    lifecycle.table().put_item(
        Item=item,
        ConditionExpression="#s = :creating AND create_token = :token",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":creating": "CREATING", ":token": token},
    )
    return item

def get_playground_record(user_id):
    db.validate_user_id(user_id)
    res = lifecycle.table().get_item(Key={"user_id": user_id}, ConsistentRead=True)
    return res.get("Item")

def playground_view(item):
    user_id = item.get("user_id")
    schema_name = item.get("schema_name") or db.WORKSPACE_SCHEMA
    idle = int(os.environ.get("IDLE_MINUTES", "30"))
    expires = int(item.get("last_active_at", 0)) + idle * 60
    return {
        "user_id": user_id,
        "database_name": item.get("database_name") or db.tenant_name(user_id),
        "schema_name": schema_name,
        "status": item.get("status", "ACTIVE"),
        "created_at": int(item.get("created_at", 0)),
        "last_active_at": int(item.get("last_active_at", 0)),
        "idle_minutes": idle,
        "expires_at": expires,
        "warning_at": max(int(item.get("last_active_at", 0)), expires - 300),
        "server_time": int(time.time()),
    }

def generate_upload_url(user_id, filename, content_type="text/csv"):
    s3 = boto3.client("s3", region_name="us-east-1")
    bucket = os.environ.get("DATA_BUCKET", "sqlpg-data-2026")
    key = f"uploads/{user_id}/{filename}"
    
    url = s3.generate_presigned_url(
        ClientMethod="put_object",
        Params={
            "Bucket": bucket,
            "Key": key,
            "ContentType": content_type
        },
        ExpiresIn=300
    )
    return {
        "upload_url": url,
        "s3_key": key,
        "expires_in_seconds": 300
    }

def lambda_handler(event, context):
    path = event.get("rawPath", event.get("path", "/session"))
    method = event.get("requestContext", {}).get("http", {}).get("method", event.get("httpMethod", "GET")).upper()
    
    print(f"DEBUG: path={path}, method={method}")

    if method == "OPTIONS":
        return {"statusCode": 200, "headers": cors_headers(), "body": ""}

    user_id = extract_user_id(event)
    if not user_id:
        return {"statusCode": 401, "headers": cors_headers(), "body": json.dumps({"error": "Unauthorized: Missing or invalid authentication token"})}

    try:
        db.validate_user_id(user_id)
    except ValueError as e:
        return {"statusCode": 400, "headers": cors_headers(), "body": json.dumps({"error": str(e)})}

    # --- Route: /upload-url ---
    if path.endswith("/upload-url"):
        if method != "POST":
            return {"statusCode": 405, "headers": cors_headers(), "body": json.dumps({"error": "Method not allowed on upload-url"})}
            
        try:
            body = json_object(event)
        except ValueError as exc:
            return {"statusCode": 400, "headers": cors_headers(),
                    "body": json.dumps({"error": str(exc)})}
                
        filename = body.get("filename", "dataset.csv")
        content_type = body.get("content_type", "text/csv")
        if any(not isinstance(value, str) or not value.strip() for value in (filename, content_type)):
            return {"statusCode": 400, "headers": cors_headers(),
                    "body": json.dumps({"error": "filename and content_type must be non-empty text"})}
        
        try:
            result = generate_upload_url(user_id, filename, content_type)
            return {
                "statusCode": 200,
                "headers": cors_headers(),
                "body": json.dumps(result)
            }
        except Exception:
            logger.exception("could not create an upload URL for %s", user_id)
            return {
                "statusCode": 500,
                "headers": cors_headers(),
                "body": json.dumps({"error": internal_error(context)})
            }

    # --- Route: /session ---
    if path.endswith("/session"):
        try:
            if method == "GET":
                item = get_playground_record(user_id)
                if from_old_design(item):
                    item = None  # the client then sends POST /session, which replaces it
                if not item or item.get("status") != "ACTIVE":
                    return {"statusCode": 404, "headers": cors_headers(), "body": json.dumps({"error": "No active playground found"})}
                return {"statusCode": 200, "headers": cors_headers(), "body": json.dumps(playground_view(item))}

            elif method == "POST":
                item = provision_aws_database(user_id)
                return {
                    "statusCode": 201 if item.get("created_at") == item.get("last_active_at") else 200,
                    "headers": cors_headers(),
                    "body": json.dumps(playground_view(item))
                }

            elif method == "DELETE":
                logs = delete_aws_playground(user_id)
                return {"statusCode": 200, "headers": cors_headers(), "body": json.dumps({"status": "DELETED", "actions": logs})}

            return {"statusCode": 405, "headers": cors_headers(), "body": json.dumps({"error": f"Method {method} not allowed on session"})}
        except lifecycle.SessionUnavailable:
            raise  # the Router turns this into 409 SESSION_UNAVAILABLE
        except Exception:
            logger.exception("%s /session failed for %s", method, user_id)
            return {"statusCode": 500, "headers": cors_headers(), "body": json.dumps({"error": internal_error(context)})}

    return {"statusCode": 404, "headers": cors_headers(), "body": json.dumps({"error": f"Path {path} not found"})}
