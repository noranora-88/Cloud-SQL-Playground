"""HTTP API Lambda authorizer using a simple payload-2.0 response."""

try:
    from shared.auth_utils import decode_jwt
except ModuleNotFoundError:  # Supports running tests from the repository root.
    from lambdas.shared.auth_utils import decode_jwt


def handler(event, context):
    """Authorize a Bearer JWT and expose trusted identity context."""
    headers = {
        str(key).lower(): value for key, value in (event.get("headers") or {}).items()
    }
    header = headers.get("authorization", "")
    if not isinstance(header, str) or not header.lower().startswith("bearer "):
        return {"isAuthorized": False}

    token = header[7:].strip()
    if not token:
        return {"isAuthorized": False}

    try:
        claims = decode_jwt(token)
        identity = {
            "user_id": claims["sub"],
            "email": claims["email"],
            "role": claims["role"],
        }
    except Exception:
        return {"isAuthorized": False}

    return {"isAuthorized": True, "context": identity}
