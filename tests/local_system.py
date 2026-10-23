"""Opt-in local system: real Router/JWT/PostgreSQL; in-memory AWS adapters, never AWS.

Run from repo root: python -m tests.local_system --run
Requires the disposable PostgreSQL container on 127.0.0.1:55432, database playground_owner.
This fixture is not a deployment and does not prove DynamoDB/Secrets Manager/API Gateway behavior.

For a fresh disposable postgres:16 container, create the test master/database as postgres:
    CREATE ROLE local_owner LOGIN PASSWORD 'local_owner_only' CREATEDB CREATEROLE;
    GRANT pg_signal_backend TO local_owner;
    CREATE DATABASE playground_owner OWNER local_owner;
Expose its PostgreSQL port only on 127.0.0.1:55432. Never point this fixture at a shared database.
Set RUN_LOCAL_SYSTEM=1 before --run. Fixture IDs are refused if already present, not overwritten.
Every tenant gets its own database, copied from the template database. Build it once with
LOCAL_MASTER_* pointing at this container: python -m lambdas.provisioning.setup_databases --run
(it holds the shared samples that the browser checks expect). Never point it at an AWS database.
"""

import argparse
import copy
import json
import os
import threading
import time
import uuid
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from botocore.exceptions import ClientError


UIDS = ("c0de00000001", "c0de00000002")


def refused():
    raise ClientError({"Error": {"Code": "ConditionalCheckFailedException", "Message": "local condition"}}, "LocalFixture")


def fixture_id_in_use(conn, uid, name):
    """True when the server has a role, database or schema that a fixture ID would reuse.

    Besides the current tenant name this covers the old design's role r_<uid> and schema user_<uid>.
    """
    legacy_role, legacy_schema = f"r_{uid}", f"user_{uid}"
    return bool(
        conn.run("SELECT 1 FROM pg_roles WHERE rolname IN (:name, :legacy)", name=name, legacy=legacy_role)
        or conn.run("SELECT 1 FROM pg_database WHERE datname = :name", name=name)
        or conn.run("SELECT 1 FROM pg_namespace WHERE nspname = :schema", schema=legacy_schema))


class MemoryTable:
    """Apply only the production expressions this fixture exercises; reject unknown ones."""
    def __init__(self, key="user_id"):
        self.key, self.items, self.lock = key, {}, threading.RLock()

    def get_item(self, Key, **kwargs):
        with self.lock:
            item = self.items.get(Key[self.key])
            return {"Item": copy.deepcopy(item)} if item else {}

    def condition(self, item, expression, values):
        if not expression:
            return True
        if expression.startswith("attribute_not_exists(user_id)"):
            return not item or (":creating" in values and item.get("status") == values[":creating"]
                                and item.get("create_until", 0) < values[":now"])
        if expression == "#s = :creating AND create_token = :token":
            return bool(item) and item.get("status") == values[":creating"] and item.get("create_token") == values[":token"]
        if expression == "#s = :active":
            return bool(item) and item.get("status") == values[":active"]
        if expression == "lease_token = :token AND #s = :active":
            return bool(item) and item.get("lease_token") == values[":token"] and item.get("status") == values[":active"]
        if expression == "#s = :active AND (attribute_not_exists(lease_until) OR lease_until < :now)":
            return bool(item) and item.get("status") == values[":active"] and item.get("lease_until", 0) < values[":now"]
        raise AssertionError(f"Unsupported fixture condition: {expression}")

    def put_item(self, Item, ConditionExpression=None, ExpressionAttributeValues=None, **kwargs):
        with self.lock:
            key = Item[self.key]
            if not self.condition(self.items.get(key), ConditionExpression, ExpressionAttributeValues or {}):
                refused()
            self.items[key] = copy.deepcopy(Item)
            return {}

    def update_item(self, Key, UpdateExpression, ConditionExpression=None,
                    ExpressionAttributeValues=None, ExpressionAttributeNames=None, **kwargs):
        values, names = ExpressionAttributeValues or {}, ExpressionAttributeNames or {}
        with self.lock:
            key = Key[self.key]
            item = self.items.get(key)
            if not self.condition(item, ConditionExpression, values):
                refused()
            item = self.items.setdefault(key, dict(Key))
            sets, _, removes = UpdateExpression.partition(" REMOVE ")
            if sets.startswith("SET "):
                for assignment in sets[4:].split(","):
                    name, value = (part.strip() for part in assignment.split("="))
                    item[names.get(name, name)] = copy.deepcopy(values[value])
            elif sets.startswith("REMOVE "):
                removes = sets[7:]
            else:
                raise AssertionError(f"Unsupported fixture update: {UpdateExpression}")
            for name in removes.split(","):
                item.pop(names.get(name.strip(), name.strip()), None)
            return {}

    def delete_item(self, Key, ConditionExpression=None, ExpressionAttributeValues=None, **kwargs):
        with self.lock:
            key = Key[self.key]
            if not self.condition(self.items.get(key), ConditionExpression, ExpressionAttributeValues or {}):
                refused()
            self.items.pop(key, None)
            return {}


class LocalSystem:
    def __init__(self):
        self.stack = ExitStack()
        self.users, self.playgrounds = MemoryTable("email"), MemoryTable()
        self.secrets = {"local/system/master": {"username": "local_owner", "password": "local_owner_only"}}

    def Table(self, name):
        if name == "local-system-users":
            return self.users
        if name == "local-system-playgrounds":
            return self.playgrounds
        raise AssertionError(f"Unexpected local table: {name}")

    def client(self, service, **kwargs):
        if service not in ("s3", "secretsmanager"):
            raise AssertionError(f"AWS service is not allowed: {service}")
        return self

    def resource(self, service, **kwargs):
        if service != "dynamodb":
            raise AssertionError(f"AWS resource is not allowed: {service}")
        return self

    def get_secret_value(self, SecretId):
        return {"SecretString": json.dumps(self.secrets[SecretId])}

    def create_secret(self, Name, SecretString):
        if Name in self.secrets:
            raise ClientError({"Error": {"Code": "ResourceExistsException"}}, "CreateSecret")
        self.secrets[Name] = json.loads(SecretString)
        return {"ARN": "local:" + Name}

    def put_secret_value(self, SecretId, SecretString):
        self.secrets[SecretId] = json.loads(SecretString)

    def describe_secret(self, SecretId):
        return {"ARN": "local:" + SecretId}

    def delete_secret(self, SecretId, **kwargs):
        self.secrets.pop(SecretId.removeprefix("local:"), None)

    def get_object(self, **kwargs):
        raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")

    def generate_presigned_url(self, **kwargs):
        return "http://127.0.0.1:4180/local-upload-not-implemented"

    def start(self):
        if os.environ.get("RUN_LOCAL_SYSTEM") != "1":
            raise RuntimeError("Set RUN_LOCAL_SYSTEM=1 for the disposable local fixture")
        self.stack.enter_context(patch.dict(os.environ, {
            "AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test",
            "AWS_EC2_METADATA_DISABLED": "true", "AWS_DEFAULT_REGION": "us-east-1", "LOCAL": "1",
            "DB_SECRET_NAME": "local/system/master", "DB_HOST": "127.0.0.1", "DB_PORT": "55432",
            "DB_NAME": "playground_owner", "PLAYGROUNDS_TABLE": "local-system-playgrounds",
            "USERS_TABLE": "local-system-users", "IDLE_MINUTES": "30",
        }))
        self.stack.enter_context(patch("boto3.client", side_effect=self.client))
        self.stack.enter_context(patch("boto3.resource", side_effect=self.resource))
        import app
        from lambdas.shared import db, auth_utils
        from lambdas.dataset import handler as dataset
        from lambdas.login import app as login
        self.router, self.db = app, db
        self.stack.enter_context(patch.object(dataset, "s3", self))
        self.stack.enter_context(patch.object(login, "_table", self.users))
        self.stack.enter_context(patch.object(auth_utils, "_jwt_key", None))
        for number, uid in enumerate(UIDS, 1):
            # Fixed fixture IDs must be unused; do not overwrite an existing playground.
            conn = db.master()
            try:
                if fixture_id_in_use(conn, uid, db.tenant_name(uid)):
                    raise RuntimeError("Local fixture ID already exists; inspect before cleanup")
            finally:
                conn.close()
            password_hash, salt = auth_utils.hash_password("Demo#2026")
            self.users.items[f"student{number}@test.com"] = {
                "email": f"student{number}@test.com", "user_id": uid, "role": "student",
                "salt": salt, "password_hash": password_hash,
            }
        state = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass  # Do not log credentials, tokens or request bodies.

            def dispatch(self):
                parsed = urlsplit(self.path)
                started = time.monotonic()
                request_id = "local-" + uuid.uuid4().hex
                event = {"rawPath": parsed.path, "headers": dict(self.headers),
                         "body": self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8") or None,
                         "queryStringParameters": {key: value[0] for key, value in parse_qs(parsed.query).items()},
                         "requestContext": {"http": {"method": self.command}}}
                context = SimpleNamespace(aws_request_id=request_id,
                    get_remaining_time_in_millis=lambda: max(0, int(15000 - (time.monotonic() - started) * 1000)))
                public = parsed.path in ("/health", "/auth/login") or (
                    parsed.path == "/api/playground/share" and self.command == "GET")
                if not public and self.command != "OPTIONS":
                    allowed = state.router.authorizer_handler(event, context)
                    if not allowed["isAuthorized"]:
                        response = {"statusCode": 401, "body": '{"message":"Unauthorized"}'}
                    else:
                        event["requestContext"]["authorizer"] = {"lambda": allowed["context"]}
                        response = state.router.lambda_handler(event, context)
                else:
                    response = state.router.lambda_handler(event, context)
                body = response.get("body", "").encode("utf-8")
                self.send_response(response["statusCode"])
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Access-Control-Allow-Origin", "http://127.0.0.1:4173")
                self.send_header("Access-Control-Allow-Headers", "content-type,authorization,x-user-id")
                self.send_header("Access-Control-Allow-Methods", "GET,POST,DELETE,OPTIONS")
                self.send_header("x-amzn-requestid", request_id)  # Locally generated, not an AWS request ID.
                self.end_headers()
                self.wfile.write(body)

            do_GET = do_POST = do_DELETE = do_OPTIONS = dispatch

        self.server = ThreadingHTTPServer(("127.0.0.1", 4180), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self

    def close(self):
        if hasattr(self, "server"):
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(timeout=5)
        # Only fixture playgrounds created by this process belong to it.
        for uid in UIDS:
            if uid in self.playgrounds.items:
                self.db.drop_playground(uid)
        self.stack.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    if not args.run:
        parser.error("pass --run and set RUN_LOCAL_SYSTEM=1")
    system = LocalSystem()
    try:
        system.start()
        print("LOCAL ONLY: Router/JWT/PostgreSQL real; AWS adapters in memory. API 127.0.0.1:4180", flush=True)
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        system.close()


if __name__ == "__main__":
    main()
