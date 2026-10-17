"""Authentication helper to extract verified user identity strictly from tokens."""

import os


def get_authenticated_user_id(event):
    """ดึง user_id จาก Claims ที่ผ่านการ Validate โดย Authorizer หรือ Bearer Token เท่านั้น

    ไม่อนุญาตให้อ่าน user_id จาก query string, header x-user-id, body หรือ event เด็ดขาด
    เพื่อป้องกันช่องโหว่ Insecure Direct Object Reference (IDOR) และการปลอมแปลงตัวตน
    """
    # 1. ตรวจจาก HTTP API v2 JWT Authorizer
    jwt_claims = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("jwt", {})
        .get("claims", {})
    )
    user_id = jwt_claims.get("sub") or jwt_claims.get("username")
    if user_id:
        return user_id

    # 2. ตรวจจาก Lambda Authorizer (Simple Response context)
    authorizer_ctx = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("lambda", {})
    )
    if authorizer_ctx.get("user_id"):
        return authorizer_ctx["user_id"]

    # 3. ถอดรหัสจาก Authorization Header โดยตรงด้วย Secret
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