"""Session Handler for Provisioning and Managing User Playground Schemas."""

import json
import os
import secrets
import time
import boto3
from lambdas.shared import db
from lambdas.shared.auth import get_authenticated_user_id

AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
DYNAMODB_TABLE = os.environ.get("DYNAMODB_TABLE", "sqlpg-playgrounds")

dynamodb = boto3.resource("dynamodb", region_name=AWS_REGION)
table = dynamodb.Table(DYNAMODB_TABLE)


def cors_headers():
    return {
        "Content-Type": "application/json",
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "Content-Type,Authorization,X-User-Id",
        "Access-Control-Allow-Methods": "GET,POST,DELETE,OPTIONS",
    }


def lambda_handler(event, context):
    http_method = (
        event.get("requestContext", {}).get("http", {}).get("method")
        or event.get("httpMethod")
    )

    if http_method == "OPTIONS":
        return {"statusCode": 200, "headers": cors_headers(), "body": ""}

    if http_method == "POST":
        try:
            # 1. ยืนยันตัวตนและดึง user_id ผ่าน Authorizer
            user_id = get_authenticated_user_id(event)
        except PermissionError as e:
            return {
                "statusCode": 401,
                "headers": cors_headers(),
                "body": json.dumps({"error": str(e)}),
            }

        try:
            # 2. Provision RDS Role และ Schema (user_<user_id>)
            password = secrets.token_urlsafe(24)
            secret_arn = db.create_user_secret(user_id, password)
            playground = db.create_playground(user_id, password=password)

            # 3. บันทึก Session ลง DynamoDB
            now = int(time.time())
            table.put_item(
                Item={
                    "user_id": user_id,
                    "schema_name": playground["schema_name"],
                    "status": "ACTIVE",
                    "created_at": now,
                    "last_active_at": now,
                    "secret_arn": secret_arn,
                    "idle_minutes": 30,
                }
            )

            return {
                "statusCode": 201,
                "headers": cors_headers(),
                "body": json.dumps({
                    "schema_name": playground["schema_name"],
                    "status": "ACTIVE",
                    "created_at": now,
                    "last_active_at": now,
                    "idle_minutes": 30,
                }),
            }
        except Exception as e:
            return {
                "statusCode": 500,
                "headers": cors_headers(),
                "body": json.dumps({"status": "error", "message": str(e)}),
            }

    return {
        "statusCode": 405,
        "headers": cors_headers(),
        "body": json.dumps({"error": "Method Not Allowed"}),
    }