"""Run the Person 3 security scenarios against the deployed Lambdas.

This script is intended for an authenticated AWS CloudShell.  It reads the JWT
key only in memory and never prints tokens, password hashes, salts, or secrets.
"""

import json
import time

import boto3
import jwt


REGION = "us-east-1"
LOGIN_FUNCTION = "sqlpg-login"
AUTHORIZER_FUNCTION = "sqlpg-authorizer"
USERS_TABLE = "sqlpg-users"
JWT_SECRET_NAME = "sqlpg/jwt-secret"
DEMO_EMAIL = "student1@test.com"
DEMO_PASSWORD = "Demo#2026"


lambda_client = boto3.client("lambda", region_name=REGION)


def invoke(function_name, event):
    response = lambda_client.invoke(
        FunctionName=function_name,
        InvocationType="RequestResponse",
        Payload=json.dumps(event).encode("utf-8"),
    )
    payload = json.loads(response["Payload"].read())
    if response.get("FunctionError"):
        raise RuntimeError(f"{function_name} returned FunctionError")
    return payload


def authorize(token=None, extra_headers=None):
    headers = dict(extra_headers or {})
    if token is not None:
        headers["authorization"] = f"Bearer {token}"
    return invoke(AUTHORIZER_FUNCTION, {"headers": headers})


def login(email, password):
    return invoke(
        LOGIN_FUNCTION,
        {"body": json.dumps({"email": email, "password": password})},
    )


def main():
    secret = boto3.client("secretsmanager", region_name=REGION).get_secret_value(
        SecretId=JWT_SECRET_NAME
    )["SecretString"]
    user = (
        boto3.resource("dynamodb", region_name=REGION)
        .Table(USERS_TABLE)
        .get_item(Key={"email": DEMO_EMAIL})["Item"]
    )

    now = int(time.time())
    claims = {
        "sub": user["user_id"],
        "email": user["email"],
        "role": user["role"],
        "iat": now,
        "exp": now + 600,
    }
    valid = jwt.encode(claims, secret, algorithm="HS256")
    expired_claims = {**claims, "iat": now - 7200, "exp": now - 3600}
    expired = jwt.encode(expired_claims, secret, algorithm="HS256")
    wrong_key = jwt.encode(
        claims, "wrong-signing-key-with-at-least-32-bytes", algorithm="HS256"
    )
    none_algorithm = jwt.encode(claims, None, algorithm="none")

    no_header = authorize()
    garbage = authorize("abc")
    expired_result = authorize(expired)
    wrong_key_result = authorize(wrong_key)
    none_result = authorize(none_algorithm)
    forged = authorize(valid, {"x-user-id": "ffffffffffff"})

    wrong_password = login(DEMO_EMAIL, "not-the-password")
    wrong_email = login("nobody@test.com", DEMO_PASSWORD)
    wrong_password_body = json.loads(wrong_password["body"])
    wrong_email_body = json.loads(wrong_email["body"])

    results = {
        "no_header": no_header == {"isAuthorized": False},
        "garbage_token": garbage == {"isAuthorized": False},
        "expired_token": expired_result == {"isAuthorized": False},
        "wrong_signing_key": wrong_key_result == {"isAuthorized": False},
        "alg_none": none_result == {"isAuthorized": False},
        "forged_x_user_id": (
            forged.get("isAuthorized") is True
            and forged.get("context", {}).get("user_id") == user["user_id"]
        ),
        "wrong_password": wrong_password.get("statusCode") == 401,
        "wrong_email_same_message": (
            wrong_email.get("statusCode") == 401
            and wrong_email_body == wrong_password_body
        ),
    }
    print(json.dumps(results, indent=2, sort_keys=True))
    if not all(results.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
