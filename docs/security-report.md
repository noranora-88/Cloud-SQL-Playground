# Security report — Person 3 authentication

Updated: 2026-10-02 (Asia/Bangkok).
Source baseline: main at `1129960`; repository and GitHub review only.
Scope: custom login, JWT Authorizer, tenant identity, and remaining demo verification.

## Current implementation and evidence

Authentication is implemented without Cognito. Main stores salted password hashes in DynamoDB, issues two-hour HS256 JWTs, and verifies them through a Lambda Authorizer. PostgreSQL is RDS PostgreSQL, with a schema and role per user.

[PR #14](https://github.com/dewdew978/Cloud-AWS/pull/14) merged the original Auth work. [PR #17](https://github.com/dewdew978/Cloud-AWS/pull/17) merged integration and Person 3's `85a1271` configuration fix. [PR #18](https://github.com/dewdew978/Cloud-AWS/pull/18) merged the identity documentation. The older missing-route and login-contract blockers have been superseded by [api.md](api.md) and the reported live API results.

The team reports account `540712150684`, region `us-east-1`, and API `https://68wnttcz0k.execute-api.us-east-1.amazonaws.com`. Main routes HTTP requests through `test-infra-lambda` (`app.lambda_handler`) directly from API Gateway, without ALB. The Router calls `lambdas.login.app.handler`; Authorizer events call `lambdas.authorizer.app.handler`. The original separate `sqlpg-login` and `sqlpg-authorizer` tests were in account `952849245929`. Their memory/VPC settings are historical and do not describe the team's current Router.

Person 1 reports 22/22 API checks after PR #27; see [e2e-live-test-results.md](e2e-live-test-results.md). That run covers valid login, wrong password, missing-token rejection, spoofed-header handling, and the API lifecycle. It does not establish malformed/expired/wrong-key/unsigned JWT rejection through Gateway, two-user database isolation, browser login/CORS, CSV export, or natural idle expiration. No AWS configuration or live result was independently verified during this documentation update.

## Passwords and login configuration

- Main uses PBKDF2-HMAC-SHA256 with 200,000 iterations, a random 16-byte salt, and `hmac.compare_digest`. Some older integration prose says 100,000; the canonical source uses 200,000.
- Email is trimmed and lowercased. Wrong email and wrong password use the same HTTP 401 body. Missing/malformed login fields return 400.
- `USERS_TABLE` is mandatory; no default table silently masks a deployment error. `JWT_SECRET_NAME` identifies the signing secret.
- The reported team secret is `jwt-secret`. The original account used `sqlpg/jwt-secret`; confirm the configured name rather than assuming the old one.
- Seeded demo accounts are for the class Lab. PR #23 registration remains open and parked, and its code is absent from this main baseline.

Rate limiting, recovery, and verified email are future public-service considerations, not controls claimed as implemented here.

## JWT validation and Gateway behavior

The token requires `sub`, `email`, `role`, `iat`, and `exp`. Main restricts decoding to HS256, validates `sub` as exactly 12 lowercase hex characters, and defaults to a two-hour lifetime. JWTs contain no password or database credentials.

The Authorizer returns `{"isAuthorized": false}` for invalid credentials and trusted `user_id`, `email`, and `role` context for valid credentials. Missing Authorization has reported Gateway HTTP 401 evidence. HTTP 403 for malformed, expired, wrong-key, and `alg=none` tokens remains the expected simple-authorizer behavior, not a newly verified Gateway result.

The actual Authorizer cache TTL and identity-source configuration are unknown in this review. A formerly planned 300-second TTL is not evidence of a deployed value. Confirm caching before expiry tests; document rejection after token expiration and any configured cache window separately. Any successful protected response with an invalid token requires investigation.

The signing key is read from Secrets Manager and cached by the Lambda process. Key rotation and account revocation semantics have not been demonstrated. No secret is needed for the planned expired-token case: keep a normally issued demo token in memory and let it expire.

## Trusted user identity

The deployed Lambda Authorizer context is `requestContext.authorizer.lambda`, as documented in [authorizer-identity.md](authorizer-identity.md). Main's shared helper also supports trusted JWT claims or direct Bearer-token verification; it never treats a client `user_id` header, query, or body field as authenticated identity.

The main Router and handlers use these verified identities. Incoming `X-User-Id` is not overwritten by an ALB boundary; application handlers ignore it as an identity source. Person 1 reports query/header spoofing returned only the token owner's identity.

`POST /upload-url` is the documented exception to Gateway Authorizer wiring: its route is NONE, and its handler verifies the Bearer JWT itself. The owner reports 401 without a token and 200 with a valid one. Public share reads are intentionally unauthenticated. Test each boundary according to [api.md](api.md), rather than claiming every route has the same Gateway authorization configuration.

## Database and cleanup controls

Each student has its own database `stu_<user_id>` and a login role of the same name, and works in the schema `workspace` inside it (changed on 2026-10-22; the assessment above this line was written for the earlier schema `user_<user_id>` / role `r_<user_id>` design). The helper creates student roles with `NOSUPERUSER NOCREATEDB NOCREATEROLE`, connection limit 3, the `workspace` search path, and a 10-second statement timeout. Only the student's role may connect to its database (`REVOKE ALL ... FROM PUBLIC`), so another student cannot log in to it or see its tables and definitions in the catalog; role and database names stay visible server-wide (`database/README.md`, isolation probe P02 to P04 and P11). Query SQL uses the student connection; the master connection provisions and removes resources.

The query regex blocks operations including DROP DATABASE, ALTER SYSTEM, role changes, GRANT/REVOKE, and SET ROLE. It does not explicitly match `DROP SCHEMA public CASCADE`; that case depends on database privileges and must be verified without assuming a regex HTTP 403. Cross-user read/write denial also requires two-user evidence.

The reported RDS deployment is private and uses LabRole. Network settings and role privilege flags need owner-provided evidence for the actual test deployment. LabRole is a Lab constraint, not a least-privilege production claim.

PR #25 coordinates protected database requests and Cleanup through DynamoDB leases. Busy/deleting sessions return 409. A missing session returns 404 for GET /session after PR #27. Cleanup deletes the tenant database and role `stu_<uid>`, then the user secret `sqlpg/pg/<user_id>`, and then the session record; it does not leave a DELETED session record. DELETE /session returns 200 with successful actions, or an error if resource removal fails.

[Issue #21](https://github.com/dewdew978/Cloud-AWS/issues/21) later reports four manual deletions and one scheduled deletion using a backdated activity timestamp. The reported final state is `DRY_RUN=true`, EventBridge rule DISABLED, and playground-table TTL DISABLED. This is owner-reported historical evidence, separate from the API runner and not proof of current settings or natural browser inactivity. Real idle deletion cannot pass while dry-run is true or the schedule is disabled. Update 2026-10-23: 607space reports the schedule is now ENABLED with `DRY_RUN=false` (not verified by the team); the final state above is therefore superseded.

## Browser and evidence handling

API-level CORS is documented to answer preflight with 204 and allow Authorization/Content-Type. The Login Lambda's own OPTIONS response is 200 with an empty object and only the response helper's headers; it is not proof of browser CORS by itself. Confirm behavior from the real frontend origin.

Browser login needs a token for protected requests. Record where the frontend keeps it; avoid persistent token storage where practical. Never include token/password values, hashes/salts, signing secrets, cookies, presigned URLs, or unredacted HAR files in shared evidence. Whether browser storage and logs meet these requirements remains a test, not a reported pass.

## Verification status

| Control | Evidence and remaining work |
| --- | --- |
| Original Auth local/direct tests | Historical 17/17 local, then 19/19 after identity alignment; 8/8 direct Lambda cases in account 952849245929 |
| PR #17 configuration | Historical 31/31 tests; owner reports USERS_TABLE configured and smoke tests after 85a1271 |
| Team API lifecycle | Owner-reported 22/22 in account 540712150684 after PR #27 |
| Missing token / identity spoofing | Included in reported team API checks |
| Invalid JWTs through Gateway | Pending; direct results are not Gateway status evidence |
| Two-user SQL isolation | Pending for Person 3's team-account demo run |
| Browser login, CORS, export | Pending frontend integration and live browser checks |
| Cleanup | Later owner reports manual/scheduled tests. 607space reported on 2026-10-23 that Cleanup is ENABLED at `rate(5 minutes)` with `DRY_RUN=false` and `IDLE_MINUTES=30`; the team has not verified this against AWS, and natural browser idle expiry is untested |

Follow [the October 5–7 test plan](per3-demo-test-plan-2026-10-05-07.md) and [the daily checklist](test-checklist.md). Keep [security-test-results.md](security-test-results.md) as historical direct-invocation evidence; its old route/ALB wording does not describe the current architecture. [bugs.md](bugs.md) retains historical drafts; do not treat its old blocker statuses as fresh observations.
