# Login and authorization sequence

![ลำดับการล็อกอินและตรวจสิทธิ์: ผู้ใช้เรียก POST /auth/login ผ่าน API Gateway ไป Router Lambda ที่อ่านผู้ใช้จาก DynamoDB ตรวจรหัสผ่านด้วย PBKDF2 อ่านคีย์ JWT จาก Secrets Manager แล้วออก JWT ส่วนคำขอที่ต้องมีสิทธิ์ผ่าน JWT Authorizer ก่อนส่ง identity ไป Router](images/login-sequence.png)

<details>
<summary>ซอร์ส Mermaid (แก้ไขได้)</summary>

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant Web as CloudFront web app
    participant API as API Gateway HTTP API
    participant Router as Router Lambda (test-infra-lambda)
    participant Users as DynamoDB sqlpg-users
    participant Secrets as Secrets Manager
    participant Auth as Lambda authorizer (JWT)

    User->>Web: Enter email and password
    Web->>API: POST /auth/login
    API->>Router: Payload 2.0 event (no authorizer)
    Router->>Users: GetItem(email)
    Users-->>Router: user_id, role, salt, password_hash
    Router->>Router: PBKDF2-HMAC-SHA256 + constant-time compare
    Router->>Secrets: Get JWT signing key (cold start only)
    Secrets-->>Router: HS256 key
    Router-->>API: token, role, user_id, expires_at
    API-->>Web: HTTP 200 JSON
    Web-->>User: Login complete

    User->>Web: Request protected action
    Web->>API: Authorization: Bearer JWT
    API->>Auth: Authorizer payload 2.0 event
    Auth->>Secrets: Get JWT signing key (cold start only)
    Secrets-->>Auth: HS256 key
    Auth->>Auth: Verify signature, algorithm, expiry, required claims
    alt Token valid
        Auth-->>API: isAuthorized=true + user_id/email/role context
        API->>Router: Invoke with requestContext.authorizer.lambda
        Router-->>User: Authorized response
    else Token missing or invalid
        Auth-->>API: isAuthorized=false
        API-->>User: 401/403
    end
```

</details>

The authorizer context (`requestContext.authorizer.lambda`), not a
client-supplied `x-user-id`, is the trusted identity source. Handlers must read
`user_id` from that context only and ignore `x-user-id`, query string and body
values.

## Deployed path

API Gateway invokes the Lambda directly. There is no load balancer in the
request path. An earlier version of this diagram showed an internal ALB between
API Gateway and the protected service; that was a design option and is not what
is deployed.

The current deployment routes `/auth/login` and the protected routes to one
router Lambda, `test-infra-lambda` (handler `app.lambda_handler`), which
dispatches by path. The route table is in `INFRA_INTEGRATION_REPORT.md` on the
`feature/infra-integration-sync` branch and is pending merge into `main`.
