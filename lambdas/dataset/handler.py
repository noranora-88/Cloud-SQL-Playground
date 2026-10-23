"""Dataset Handler for listing, importing, and resetting datasets in user schema."""

import json
import logging
import os
import time
import boto3
from botocore.exceptions import ClientError
from lambdas.dataset import catalog
from lambdas.dataset.catalog import UnknownDataset, normalize_dataset_id  # noqa: F401  (callers import them from here)
from lambdas.dataset.importer import import_dataset, parse_table
from lambdas.shared import db
from lambdas.shared.response import internal_error, json_object

logger = logging.getLogger(__name__)

AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
BUCKET_NAME = os.environ.get("S3_BUCKET_NAME", "sqlpg-data-2026")
s3 = boto3.client("s3", region_name=AWS_REGION)



def cors_headers():
    return {
        "Content-Type": "application/json",
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "Content-Type,Authorization,X-User-Id",
        "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
    }


def extract_user_id(event):
    """ดึง user_id จาก JWT Authorizer context, Lambda authorizer หรือ Authorization Header"""
    # 1. จาก HTTP API JWT Authorizer
    jwt_claims = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("jwt", {})
        .get("claims", {})
    )
    user_id = jwt_claims.get("sub") or jwt_claims.get("username")
    if user_id:
        return user_id

    # 2. จาก Lambda Authorizer Context
    authorizer_ctx = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("lambda", {})
    )
    if authorizer_ctx.get("user_id"):
        return authorizer_ctx["user_id"]

    # 3. ถอดรหัสจาก Authorization Header โดยตรง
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

    raise PermissionError("Unauthorized: Missing or invalid authentication token")


def read_s3_csv(dataset, table):
    """Read one table's CSV from the data bucket, under the prefix of the manifest's version."""
    response = s3.get_object(Bucket=BUCKET_NAME, Key=catalog.s3_key(dataset, table))
    return response["Body"].read().decode("utf-8")


def read_packaged_csv(dataset, table):
    """Read one table's CSV from the files packaged with the Lambda."""
    path = os.path.join(catalog.DATASETS_DIR, dataset["dataset_id"], f"{table}.csv")
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def load_dataset(norm_id):
    """Read every CSV of a dataset; return {table: text} in import order.

    All tables come from one source. The S3 copy is used only when every table is there and
    matches the manifest; otherwise every table comes from the package. Mixing the two could
    join files of different versions, and the foreign keys would then not hold.
    """
    dataset = catalog.get_dataset(norm_id)
    tables = dataset["tables"]
    current = tables[0]["name"]
    try:
        texts = {}
        for table in tables:
            current = table["name"]
            texts[current] = read_s3_csv(dataset, current)
            parse_table(table, texts[current])
        return texts
    except Exception as exc:
        # The Router Lambda emits WARNING and above only. A first table that is simply not in the
        # bucket is the normal state before datasets/v<version>/ is uploaded; anything else
        # (permissions, a later table, a header or row-count mismatch, a bug) must be visible.
        code = exc.response.get("Error", {}).get("Code") if isinstance(exc, ClientError) else None
        level = logging.INFO if current == tables[0]["name"] and code in ("NoSuchKey", "404") else logging.WARNING
        logger.log(level, "Dataset %s: S3 copy not used (table %s: %s); using the packaged files.",
                   norm_id, current, exc)
    return {table["name"]: read_packaged_csv(dataset, table["name"]) for table in tables}


def import_dataset_tables(user_id, dataset_id, csv_texts=None):
    """นำเข้าตารางข้อมูลเข้าสู่ Schema ของผู้ใช้

    ``csv_texts`` is the result of load_dataset when the caller has read the files already.
    The whole dataset is imported in one transaction (importer.import_dataset); an error is
    raised to the caller and leaves the user's tables as they were.
    """
    norm_id = normalize_dataset_id(dataset_id)
    dataset = catalog.get_dataset(norm_id)
    if csv_texts is None:
        csv_texts = load_dataset(norm_id)

    target_schema = db.WORKSPACE_SCHEMA
    conn = db.user_conn(user_id)
    try:
        conn.run(f"SET search_path TO {target_schema}")
        rows_imported = import_dataset(conn, dataset, csv_texts)
    finally:
        conn.close()

    return norm_id, target_schema, rows_imported



def reset_user_schema(user_id, dataset_id="school"):
    """ล้าง database ของผู้ใช้ให้เป็นสำเนาใหม่จาก template แล้วนำเข้าชุดข้อมูลตั้งต้นอีกครั้ง

    The dataset is checked and its files are read before anything is dropped, so an unknown
    dataset_id or an unreadable file leaves the user's tables as they were.
    """
    norm_id = normalize_dataset_id(dataset_id)
    csv_texts = load_dataset(norm_id)
    schema_name = db.WORKSPACE_SCHEMA

    # 1. Admin connection: ลบ database ของผู้ใช้แล้วสร้างใหม่ (role, รหัสผ่าน และ secret คงเดิม)
    db.reset_playground(user_id)

    # 2. นำเข้าชุดข้อมูลตั้งต้นใหม่
    _, _, rows_imported = import_dataset_tables(user_id, norm_id, csv_texts)

    # 3. อัปเดตสถานะใน DynamoDB
    try:
        dynamodb = boto3.resource("dynamodb", region_name=AWS_REGION)
        table = dynamodb.Table(os.environ.get("PLAYGROUNDS_TABLE", "sqlpg-playgrounds"))
        now_ts = int(time.time())
        table.update_item(
            Key={"user_id": user_id},
            UpdateExpression="SET #st = :st, last_active_at = :la, reset_at = :ra",
            ExpressionAttributeNames={"#st": "status"},
            ExpressionAttributeValues={
                ":st": "ACTIVE",
                ":la": now_ts,
                ":ra": now_ts,
            },
        )
    except Exception as e:
        logger.warning(f"Could not update playground record in DynamoDB: {e}")

    return schema_name, norm_id, rows_imported


def lambda_handler(event, context):
    http_method = (
        event.get("requestContext", {}).get("http", {}).get("method")
        or event.get("httpMethod")
    )
    raw_path = event.get("rawPath", event.get("path", ""))

    if http_method == "OPTIONS":
        return {"statusCode": 200, "headers": cors_headers(), "body": ""}

    # 1. GET /datasets: รายชื่อชุดข้อมูล ตารางและโจทย์ จาก manifest ใน package
    if http_method == "GET" and (raw_path == "/datasets" or raw_path.endswith("/datasets")):
        try:
            datasets = catalog.public_listing()
        except Exception as e:
            logger.error(f"Error listing datasets: {e}", exc_info=True)
            return {
                "statusCode": 500,
                "headers": cors_headers(),
                "body": json.dumps({"status": "error", "message": internal_error(context)}),
            }
        return {
            "statusCode": 200,
            "headers": cors_headers(),
            "body": json.dumps({"status": "success", "datasets": datasets}),
        }

    # ตรวจสอบสิทธิ์สำหรับ Protected Endpoints ทั้งหมด
    try:
        user_id = extract_user_id(event)
    except PermissionError as e:
        return {
            "statusCode": 401,
            "headers": cors_headers(),
            "body": json.dumps({"error": str(e)}),
        }

    # แปลง Body
    try:
        body = json_object(event)
    except ValueError as exc:
        return {"statusCode": 400, "headers": cors_headers(),
                "body": json.dumps({"error": str(exc)})}

    dataset_id = body.get("dataset_id", "school")
    if dataset_id is None or dataset_id == "":
        dataset_id = "school"
    if http_method == "POST":
        try:
            normalize_dataset_id(dataset_id)
        except UnknownDataset as e:
            return {"statusCode": 400, "headers": cors_headers(), "body": json.dumps({"error": str(e)})}
        except Exception as e:
            logger.error(f"Error checking dataset_id: {e}", exc_info=True)
            return {
                "statusCode": 500,
                "headers": cors_headers(),
                "body": json.dumps({"status": "error", "message": internal_error(context)}),
            }

    # 2. POST /api/dataset/reset: ล้างและคืนค่า Schema เริ่มต้นใหม่
    if http_method == "POST" and "reset" in raw_path:
        try:
            schema_name, norm_id, rows_imported = reset_user_schema(
                user_id, dataset_id
            )
            return {
                "statusCode": 200,
                "headers": cors_headers(),
                "body": json.dumps({
                    "status": "success",
                    "message": "Playground database has been reset successfully",
                    "schema": schema_name,
                    "dataset_id": norm_id,
                    "tables_restored": list(rows_imported.keys()),
                    "rows_imported": rows_imported,
                }),
            }
        except Exception as e:
            logger.error(f"Error resetting schema: {e}", exc_info=True)
            return {
                "statusCode": 500,
                "headers": cors_headers(),
                "body": json.dumps({"status": "error", "message": internal_error(context)}),
            }

    # 3. POST /datasets/import หรือ /api/dataset/load: นำเข้าชุดข้อมูล
    if http_method == "POST":
        try:
            norm_id, target_schema, rows_imported = import_dataset_tables(
                user_id, dataset_id
            )
            return {
                "statusCode": 200,
                "headers": cors_headers(),
                "body": json.dumps({
                    "status": "success",
                    "scope": f"personal (schema: {target_schema})",
                    "dataset_id": norm_id,
                    "message": f"Dataset '{norm_id}' imported successfully",
                    "rows_imported": rows_imported,
                }),
            }
        except Exception as e:
            logger.error(f"Error importing dataset: {e}", exc_info=True)
            return {
                "statusCode": 500,
                "headers": cors_headers(),
                "body": json.dumps({"status": "error", "message": internal_error(context)}),
            }

    return {
        "statusCode": 405,
        "headers": cors_headers(),
        "body": json.dumps({"error": f"Method {http_method} Not Allowed on {raw_path}"}),
    }
