"""Create the four demo users in the sqlpg-users DynamoDB table."""

import datetime
import os
import sys
import uuid

import boto3


LAMBDA_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if LAMBDA_ROOT not in sys.path:
    sys.path.insert(0, LAMBDA_ROOT)

from shared.auth_utils import hash_password  # noqa: E402


USERS = (
    ("student1@test.com", "student"),
    ("student2@test.com", "student"),
    ("student3@test.com", "student"),
    ("admin@test.com", "admin"),
)


def get_default_password():
    return os.environ.get("DEMO_DEFAULT_PASSWORD", "Demo#2026")


def build_user(email, role):
    """Build one DynamoDB item with a 12-character lowercase hex user ID."""
    password_hash, salt = hash_password(get_default_password())
    return {
        "email": email,
        "user_id": uuid.uuid4().hex[:12],
        "password_hash": password_hash,
        "salt": salt,
        "role": role,
        "is_demo_account": True,
        "created_at": datetime.datetime.now(datetime.UTC).isoformat(),
    }


def seed_users(table=None):
    """Seed missing demo users without overwriting existing accounts."""
    table = table or boto3.resource("dynamodb").Table("sqlpg-users")
    results = []
    for email, role in USERS:
        existing = table.get_item(Key={"email": email}).get("Item")
        if existing:
            print("kept existing", email)
            results.append((email, "existing"))
            continue

        table.put_item(Item=build_user(email, role))
        print("seeded", email)
        results.append((email, "seeded"))
    return results


if __name__ == "__main__":
    seed_users()
