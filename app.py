"""Central router lambda handler for routing requests based on rawPath or authorizer context."""

import json
import math
from lambdas.shared import lifecycle
from lambdas.shared.auth import get_authenticated_user_id
from lambdas.shared.response import err
from lambdas.login.app import handler as auth_handler
from lambdas.authorizer.app import handler as authorizer_handler
from lambdas.dataset.handler import lambda_handler as dataset_handler
from lambdas.schema.handler import lambda_handler as schema_handler
from lambdas.session.lambda_function import lambda_handler as session_handler
from lambdas.query.handler import lambda_handler as query_handler
from lambdas.playground.share import lambda_handler as share_handler
from lambdas.admin.handler import handler as admin_handler


def lambda_handler(event, context):
    path = event.get("rawPath", event.get("path", ""))
    method = event.get("requestContext", {}).get("http", {}).get("method") or event.get("httpMethod", "GET")
    protected = path.startswith(("/session", "/datasets", "/api/dataset", "/api/schema", "/api/query", "/history"))
    if protected and method != "OPTIONS" and event.get("type") != "REQUEST":
        try:
            uid = get_authenticated_user_id(event)
            seconds = math.ceil(context.get_remaining_time_in_millis() / 1000) + 30
            # Listing/history need no playground. All DB routes share the cleanup lease.
            if (path == "/datasets" and method == "GET") or path in ("/history", "/api/query/history"):
                return route_request(event, context)
            with lifecycle.session_lease(uid, seconds, touch=method == "POST",
                    allow_missing=path == "/session" and method in ("GET", "POST")):
                return route_request(event, context)
        except PermissionError:
            return err(401, "UNAUTHORIZED", "Missing or invalid authentication token")
        except ValueError:
            return err(400, "BAD_REQUEST", "Invalid user identity")
        except lifecycle.SessionMissing as exc:
            # Same body as GET /session, so a client handles "no playground yet" in one place.
            return {
                "statusCode": 404,
                "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
                "body": json.dumps({"error": str(exc)}),
            }
        except lifecycle.SessionUnavailable as exc:
            return err(409, "SESSION_UNAVAILABLE", str(exc))
    return route_request(event, context)


def route_request(event, context):
    # ตรวจจับกรณีถูกเรียกโดยตรงจาก Lambda Authorizer (HTTP API Payload Format 2.0)
    if event.get("type") == "REQUEST" and "routeArn" in event:
        return authorizer_handler(event, context)

    raw_path = event.get("rawPath", event.get("path", ""))

    # --- Health Check ---
    if raw_path == "/health":
        return {
            "statusCode": 200,
            "headers": {
                "Content-Type": "application/json",
                "Access-Control-Allow-Origin": "*",
            },
            "body": json.dumps({"status": "ok"}),
        }


    # 1. เส้นทาง Authentication
    if raw_path == "/admin" or raw_path.startswith("/admin/"):
        return admin_handler(event, context)

    if raw_path.startswith("/auth"):
        return auth_handler(event, context)

    # 2. เส้นทาง Session Management
    if raw_path.startswith("/session") or raw_path.startswith("/upload-url"):
        return session_handler(event, context)

    # 3. เส้นทาง Dataset Ingestion & Reset
    if raw_path.startswith("/datasets") or raw_path.startswith("/api/dataset"):
        return dataset_handler(event, context)

    # 4. เส้นทาง Schema Metadata (สำหรับวาด ER Diagram)
    if raw_path.startswith("/api/schema"):
        return schema_handler(event, context)

    # 5. เส้นทาง SQL Query Execution & History
    if raw_path.startswith("/api/query") or raw_path.startswith("/history"):
        return query_handler(event, context)

    # 6. เส้นทาง Playground Share
    if raw_path.startswith("/api/playground/share"):
        return share_handler(event, context)

    return {
        "statusCode": 404,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
        },
        "body": json.dumps({"error": f"Path not found: {raw_path}"}),
    }
