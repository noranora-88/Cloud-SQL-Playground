"""Password hashing and JWT helpers shared by authentication Lambdas."""

import hashlib
import hmac
import os
import re
import secrets
import time

import boto3
import jwt


ITER = 200_000
USER_ID_PATTERN = re.compile(r"^[0-9a-f]{12}$")
_jwt_key = None
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")


def validate_user_id(user_id):
    """Return a valid provisioning-compatible user ID or raise ValueError."""
    if not isinstance(user_id, str) or USER_ID_PATTERN.fullmatch(user_id) is None:
        raise ValueError("user_id must be 12 lowercase hex characters")
    return user_id


def hash_password(password, salt=None):
    """Hash a password with PBKDF2-HMAC-SHA256 and return hash and salt."""
    salt = salt or secrets.token_hex(16)
    password_hash = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt), ITER
    ).hex()
    return password_hash, salt


def verify_password(password, salt, expected_hash):
    """Verify a password using a constant-time comparison."""
    password_hash, _ = hash_password(password, salt)
    return hmac.compare_digest(password_hash, expected_hash)


def jwt_key():
    """Load and cache the JWT signing key from local config or Secrets Manager."""
    global _jwt_key
    if _jwt_key is None:
        if os.environ.get("LOCAL"):
            _jwt_key = "local-dev-key-change-me-at-least-32-bytes"
        else:
            secrets_manager = boto3.client("secretsmanager", region_name=AWS_REGION)
            _jwt_key = secrets_manager.get_secret_value(
                SecretId=os.environ["JWT_SECRET_NAME"]
            )["SecretString"]
    return _jwt_key


def issue_jwt(user, hours=2, auth_started_at=None):
    """Issue an HS256 JWT for a user and return the token and expiry time."""
    user_id = validate_user_id(user["user_id"])
    now = int(time.time())
    started = now if auth_started_at is None else int(auth_started_at)
    claims = {
        "sub": user_id,
        "email": user["email"],
        "role": user["role"],
        "iat": now,
        "auth_started_at": started,
        "exp": min(now + hours * 3600, started + 24 * 3600),
    }
    return jwt.encode(claims, jwt_key(), algorithm="HS256"), claims["exp"]


def decode_jwt(token):
    """Return claims, or raise jwt.InvalidTokenError (including expiry)."""
    claims = jwt.decode(
        token,
        jwt_key(),
        algorithms=["HS256"],
        options={"require": ["sub", "email", "role", "iat", "exp"]},
    )
    started = claims.get("auth_started_at", claims["iat"])
    if (not isinstance(started, int) or isinstance(started, bool)
            or started > int(claims["iat"]) or int(claims["exp"]) > started + 24 * 3600):
        raise jwt.InvalidTokenError("Invalid authentication session lifetime")
    try:
        validate_user_id(claims["sub"])
    except ValueError as exc:
        raise jwt.InvalidTokenError(str(exc)) from exc
    return claims
