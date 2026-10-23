# Bug drafts

The updated Person 3 instructions require bugs to be recorded here rather than
opening issues in the read-only reference GitHub repository.

## P3-BUG-001 — Documented API contract is not deployed at the published URL

- **Owner:** Person 1 — API Gateway / routing
- **Found:** 2026-09-29
- **Severity:** High (blocks full-system test)
- **Environment:** `us-east-1`, invoke URL listed in Person 1's Notion API contract
- **Status:** Open draft

### Steps to reproduce

1. Send `GET /health` to the documented invoke URL.
2. Send `POST /auth/login` with the shared demo student's valid credentials.
3. Send unauthenticated `POST /api/playground/create`.

### Actual result

- `/health` returns HTTP 400.
- `/auth/login` returns HTTP 404.
- `/api/playground/create` returns HTTP 404.

### Expected result

- `/health` returns the documented health response.
- `/auth/login` invokes `sqlpg-login` and returns HTTP 200 for a valid demo user.
- The protected route exists and rejects a missing token with HTTP 401.

### Impact and evidence

The deployed Person 3 Lambdas both pass direct invocations, but the public login
flow and final gateway status mapping cannot be tested. No API Gateway resource
was changed because it belongs to Person 1.

### Suggested owner action

Confirm the active API ID/stage, connect `POST /auth/login` to `sqlpg-login`, and
connect the simple-response authorizer to protected routes. The Person 1 Notion
page publishes an S3 Website frontend URL, which is live and returns HTTP 200.

## P3-BUG-002 — Person 1 and Person 3 authentication contracts conflict

- **Owners:** Person 1 (API Gateway) and Person 3 (Authentication)
- **Found:** 2026-09-29 during review of Person 1's Notion API contract
- **Severity:** High (frontend and gateway integration ambiguity)
- **Status:** Partially resolved; provisioning identity convention confirmed by
  Person 2's PR #12, while the public login request/response contract still
  requires Person 1 integration confirmation

### Conflicts

| Field | Person 3 approved brief / deployed Lambda | Person 1 Notion contract |
| --- | --- | --- |
| Lambda name | `sqlpg-login` | `auth-login-lambda` |
| Login identifier | `email` | `username` |
| Token response key | `token` | `access_token` |
| Other response fields | `role`, `user_id`, `expires_at` | `token_type`, `user_id`, `expires_in` |
| User ID format | exactly 12 lowercase hex characters | example uses an 8-digit student number |
| Schema convention | Original brief example used `pg_<user_id>` | Canonical Provisioning code and PR #12 use `user_<user_id>` with DB role `r_<user_id>` |

### Impact

Person 3's Lambda and security tests pass the approved task specification, but a
frontend built only against the Notion example will send the wrong request body
and read the wrong token field. The user-ID format is now aligned across Auth
and Provisioning; schema and role naming are confirmed as `user_<user_id>` and
`r_<user_id>`.

### Required team decision

Choose one canonical contract before Person 1 wires the route. Recommended for
the current build: retain the already deployed Person 3 contract (`email`,
12-hex `user_id`, `token`) and update Person 1's API document and integration
target to `sqlpg-login`. Person 2's current database helper and PR #12 establish
`user_<user_id>` as the canonical schema name and `r_<user_id>` as the database
role. The `f00d` prefix is only a safety guard for PR #12's direct-invoke Lab
test IDs; normal authenticated users remain arbitrary 12-character lowercase
hex IDs.

Update 2026-10-22: the schema-per-user naming above is superseded. Each user
now has its own database `stu_<user_id>`, a login role of the same name and the
schema `workspace` (see `database/README.md` for the reason: other users' table
names and function/view definitions were readable through the catalog). The
12-hex `user_id` format is unchanged. `drop_playground` still removes a
leftover `user_<user_id>` schema and `r_<user_id>` role from the old design.
