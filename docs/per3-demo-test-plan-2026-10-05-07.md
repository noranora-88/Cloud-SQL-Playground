# Person 3 demo/security test plan — 5–7 October 2026

Prepared: 2026-10-02 (Asia/Bangkok).
Repository baseline: main `1129960`. Owner: Person 3; coordinate AWS with Person 1 and frontend with Person 6.
Status: preparation only; none of these cases has been executed for this plan.

## Account and environment assumptions

| Label | AWS requirement | Assumption |
| --- | --- | --- |
| LOCAL | No AWS | Repository review or frontend mock rehearsal; cannot certify live integration |
| TEAM | AWS Learner Lab must be available | Account 540712150684, us-east-1; confirm before execution |
| ORIGINAL | Historical evidence only | Account 952849245929; do not use as the team integration target |

All SEC, ISO, BR, and DM live cases below use TEAM. Each row explicitly marks AWS.
Reported API: `https://68wnttcz0k.execute-api.us-east-1.amazonaws.com`.
If Person 1 confirms a different account/API, record the replacement in the daily run header before using it; do not reuse old secrets, IDs, or deployment assumptions.

Confirm the frontend URL/build and whether it uses the real API rather than mock mode. Confirm Router commit/CodeSha256, required USERS_TABLE and JWT_SECRET_NAME configuration (names only), Authorizer cache TTL/identity sources, IDLE_MINUTES, EventBridge interval/state, Cleanup DRY_RUN, and playground-table TTL. Current values are unknown to this plan.

Issue #21 reports a 22/22 API run and later real scheduled cleanup with a backdated session. The owner reported restoring DRY_RUN=true and schedule DISABLED. Those reports are not fresh evidence for October 5–7. Registration PR #23 is parked and excluded.

Use two disposable seeded demo accounts designated by the owners, A and B, with different actual IDs. Do not assume the sample IDs in docs match DynamoDB. Only their fixtures may be imported, reset, or deleted. Do not run the lifecycle runner on an existing session: GET /session must return 404 before proceeding; 409 is not an empty account.

## Daily schedule

| Date | Priority and sequence | Deliverable |
| --- | --- | --- |
| 5 Oct | Confirm environment; LOCAL rehearsal if needed; valid login controls; issue expiry fixture early; SEC/ISO/BR cases; start natural idle wait; complete demo flow | First complete case records and prioritized blockers |
| 6 Oct | Reconfirm deployment/config; repeat SEC/ISO/BR and demo checklist; retest fixed defects; repeat natural expiry if available | Comparison with 5 Oct and regression evidence |
| 7 Oct | Reconfirm deployment/config; repeat final full checklist/security regression; verify teardown and summarize unresolved cases | Demo acceptance summary with Pass/Fail/Blocked per case |

Budget for the normally two-hour token lifetime plus any confirmed Authorizer cache window. Schedule expired-token checks and idle-expiry waits within the agreed Lab window. A closed Lab or unavailable frontend is Blocked, not Pass.

## Evidence records

For every case and each day, create a record using the template below in this file's Daily run records section. Update the corresponding row or notes in [test-checklist.md](test-checklist.md).

Store sanitized artifacts under `docs/evidence/per3/<YYYY-MM-DD>/<case-id>/` when tests are later authorized. This preparation creates no evidence or result files. Suggested filenames: `http.txt`, `browser.png`, `db-verification.txt`, `cleanup-log.txt`, and `export.csv` (demo data only).

Evidence categories used in the tables:

- **HTTP:** timestamp, method/path, HTTP status, sanitized relevant response body/headers, and apigw-requestid (or available request-ID header). Record each attempted request, not just a final retry.
- **Browser:** frontend origin/build, browser/version, sanitized console/network outcome and screenshot; show header names but redact Authorization values.
- **DB:** owner-supplied role/schema names, privilege flags, before/after marker counts, and read-only verification of resource existence. Never include database credentials.
- **Cleanup:** owner-supplied schedule/config snapshot, Lambda RequestId and log stream, last_active_at/expires_at, and post-cleanup resource checks.
- **CSV:** sample export or sanitized header/row-count comparison with the displayed result.

Never share passwords, JWTs, signing secrets, password hashes/salts, cookies, presigned URLs, or raw HAR files. Keep live tokens in memory for the test, not in evidence. Record fixture type and expiry timestamp only.

## LOCAL preparation cases

| ID | Procedure | Expected result | AWS / account | Evidence |
| --- | --- | --- | --- | --- |
| PRE-01 | Review main login, Authorizer, identity contract, API/error shapes, and required environment names | Source and plan agree; disagreements become named defects rather than undocumented assumptions | No / LOCAL | Case record with commit and file/line references |
| PRE-02 | Person 6 rehearses login/editor/history/export UI with mock mode and separate demo data | UI behavior checked; readiness gaps documented; no claim of AWS integration | No / LOCAL | Browser category, labeled mock, in case record/artifact folder |

## Gateway authentication cases

Use GET /session through the confirmed Gateway, not direct Lambda invocation. Establish an ACTIVE disposable session and a valid-token 200 control before negative cases; run another valid-token control afterwards to rule out an unavailable environment.

| ID | Procedure / fixture | Expected result | AWS / account | Evidence |
| --- | --- | --- | --- | --- |
| SEC-01 | GET /session without Authorization | 401; no session data; protected handler not reached | Yes / TEAM | HTTP; owner Gateway/Authorizer log correlation |
| SEC-02 | Bearer abc and a structurally malformed JWT | Expected 403 simple-authorizer denial; never session data or a successful protected response | Yes / TEAM | HTTP per variant; fixture labels; owner log correlation |
| SEC-03 | Keep a normally issued token; wait beyond exp; retry after the confirmed cache window if caching applies | Expected 403 after expiry/cache window; any acceptance and its timing recorded as a security finding, not silently passed | Yes / TEAM | HTTP; exp, request time, confirmed cache settings; no token |
| SEC-04 | Locally create HS256 JWT with valid-format sub/email/role/iat/future exp, signed using a random unrelated test key | Expected 403 for wrong signature; no session data | Yes / TEAM | HTTP; algorithm/fixture label; no key or token |
| SEC-05 | Locally form alg=none JWT with otherwise valid claims and an empty signature | Expected 403; unsigned token never accepted | Yes / TEAM | HTTP; unsigned-fixture label; owner log correlation |
| SEC-06 | Wrong email and wrong password in separate POST /auth/login requests | Both 401 and identical generic error body; no account-specific detail | Yes / TEAM | HTTP for both, with request credentials omitted |
| SEC-07 | Repeat missing and invalid token fixtures against POST /upload-url | Handler-level 401; no presigned URL; this route has Gateway Authorizer NONE | Yes / TEAM | HTTP; do not retain URL even for valid control |

The 403 values for SEC-02–05 are expectations from the current simple-authorizer contract, not proven Gateway observations. Record actual 401/403 mapping and escalate differences for contract review. A 5xx, unrelated 404, or lease 409 does not prove authentication rejection. Owner log correlation should show denial before the protected handler.

Expired-token fixtures must have a valid signature from the actual deployment; editing exp without re-signing only tests tampering. Normal expiry needs no signing-secret access. Use the issued token unchanged, keep the browser logged out of this fixture, and record caching observations without changing Gateway settings.

## Two-user isolation cases

Create a uniquely named marker table in each disposable personal schema through its own query API, with distinguishable values A and B. Verify positive own-schema SELECTs before attempting cross-user operations. Repeat directions A→B and B→A.

| ID | Procedure | Expected result | AWS / account | Evidence |
| --- | --- | --- | --- | --- |
| ISO-01 | With A token, send B user_id through query/header on GET /session and schema metadata, and through body on query execution; reverse roles | Responses identify the token owner and show only that owner's schema/marker; client IDs cannot switch identity | Yes / TEAM | HTTP for each surface/direction; marker results |
| ISO-02 | Through own query API, SELECT and UPDATE the other user's fully qualified marker table | Denied; normally query HTTP 400 / PostgreSQL 42501, or explicit 403 guardrail denial; no foreign rows returned or changed; owner rechecks marker | Yes / TEAM | HTTP per direction/operation; DB before/after counts |
| ISO-03 | Reset or delete only A's disposable session after isolation checks; query B afterwards | B's role/schema/marker survive unchanged; A cleanup succeeds or is recorded as failed | Yes / TEAM | HTTP lifecycle and B control; owner DB/resource verification |

If fixture setup or ownership cannot be confirmed, mark Blocked. A failed positive control makes a cross-user denial inconclusive. Do not reset B to hide a failed isolation check.

## Browser cases

| ID | Procedure | Expected result | AWS / account | Evidence |
| --- | --- | --- | --- | --- |
| BR-01 | From confirmed real frontend origin, login with valid/invalid demo credentials, then logout | Valid login 200 and app opens; invalid login 401 with usable UI; logout clears client auth state | Yes / TEAM | Browser and HTTP; token presence only, value redacted |
| BR-02 | Observe browser preflight for JSON login, protected query, and dataset import, with Authorization/Content-Type | Gateway preflight normally 204; origin/method/header permitted; actual responses readable; no CORS errors; preflight does not require token | Yes / TEAM | Browser plus sanitized OPTIONS/actual response headers |
| BR-03 | Inspect storage policy and console/network evidence; switch A/B in separate browser profiles | No passwords in storage/logs; no token values exposed in shared evidence; storage location recorded; sessions/history do not mix across users | Yes / TEAM | Browser; storage key names only; no raw HAR |

The Login Lambda's direct OPTIONS 200 is not a browser preflight pass. Inspect requests from the actual frontend origin. Record the frontend's token persistence policy rather than asserting all browser storage must contain no token whatsoever.

## Demo cases

| ID | Procedure | Expected result | AWS / account | Evidence |
| --- | --- | --- | --- | --- |
| DM-01 | Check GET /session 404, then POST /session and GET /session | Create 201; ACTIVE personal schema and role; GET 200 with timing fields | Yes / TEAM | HTTP; owner ID/schema mapping |
| DM-02 | POST /datasets/import school; inspect GET /api/schema/metadata and UI | 200; students 50/enrollments 150; tables/keys visible in personal schema | Yes / TEAM | HTTP and Browser; DB counts when available |
| DM-03 | SELECT known rows and repeat with explain=true | 200; correct rows, execution_time_ms, EXPLAIN JSON; UI renders results | Yes / TEAM | HTTP and Browser |
| DM-04 | Submit harmless syntactically invalid SELECT | 400; readable error without credentials; next valid query works | Yes / TEAM | HTTP and Browser, including recovery |
| DM-05 | Submit DROP DATABASE fixture through query API | 403 before SQL execution; no database resource altered | Yes / TEAM | HTTP; owner confirms no execution/resource change |
| DM-06 | In owner-approved demo environment, submit DROP SCHEMA public CASCADE | Must be denied and shared objects unchanged; main regex does not block this text, so expected database denial is normally 400 / 42501 | Yes / TEAM | HTTP plus owner DB before/after evidence |
| DM-07 | Open History after valid and failed queries | 200; appropriate recent statements/statuses for current user | Yes / TEAM | HTTP and Browser |
| DM-08 | Export displayed SELECT result to CSV | File columns/rows match displayed result; valid quoting; no credentials; missing UI feature is Blocked | Yes / TEAM | CSV comparison and Browser |
| DM-09 | Create share and open it without login | POST 201; public GET 200; documented snapshot fields (including public created_by), no credentials | Yes / TEAM | HTTP and Browser; record persistent share ID |
| DM-10 | Stop activity and observe natural idle expiration | Warning at warning_at; after expiry and a real schedule cycle, resources gone and GET /session 404 | Yes / TEAM; requires owner-prepared real cleanup | Cleanup, HTTP, Browser, DB |
| DM-11 | Explicitly delete an ACTIVE disposable session after other tests | DELETE 200 with successful actions; GET 404; schema/role/secret/session absent | Yes / TEAM | HTTP; DB/Cleanup resource-verification categories |

DM-06 is a security acceptance test, not a guarantee from current code. Require Person 1 to confirm the student role lacks public-schema ownership/privileges and that shared objects are protected before attempting it. If that cannot be established, mark Blocked; do not execute destructive SQL merely to discover ownership.

### Natural idle-expiry procedure

1. Person 1 confirms the disposable account and an agreed test window, TTL DISABLED, real cleanup DRY_RUN=false, and schedule ENABLED. Any configuration change is a later owner action, not authorized by this preparation.
2. Record IDLE_MINUTES, schedule interval, server_time, last_active_at, warning_at, and expires_at. Close other tabs and stop background POSTs that refresh last_active_at. A continuing refresh invalidates the idle observation.
3. Observe the frontend warning; let time pass naturally beyond expires_at and the next schedule cycle (default idle 30 minutes, interval 5 minutes, if confirmed). Retain a still-valid token for the final status check.
4. Capture the scheduled invocation RequestId and owner verification that user schema/role, sqlpg/pg/<id> secret, and DynamoDB session record are absent. GET /session must return 404, not 409. Verify B remains intact.
5. Record the owner's post-test schedule/DRY_RUN state. Do not enable, disable, invoke, or backdate anything yourself under this preparation-only instruction.

DRY_RUN=true or schedule DISABLED makes real idle deletion Blocked. A manual invocation or backdated last_active_at is a different test and cannot satisfy DM-10. GET status polling does not touch activity in current Router code, but confirm the frontend's background behavior.

## Execution boundaries and completion

The existing 22-check runner may be used later with a confirmed empty disposable account and --run; it imports, resets, deletes, and leaves a persistent share snapshot. It does not replace this plan's invalid-JWT, isolation, browser, export, or natural-idle cases.

No live test, fixture mutation, AWS configuration change, push, or PR submission is authorized by writing this plan. In later execution, stop on unexpected access or destructive scope and retain sanitized evidence. Leave failures visible; cleanup only designated demo fixtures in coordination with the owners. Share snapshots need an explicit owner cleanup decision because main has no share-delete API.

## Daily run records

All dates and cases are Pending. Use one copy of this template per case per day:

- Date/time (Asia/Bangkok), tester, case ID:
- Account/region/API, frontend URL/build, source commit, Router CodeSha256:
- Relevant cache/cleanup config and owner confirmation:
- Preconditions/fixture labels (no credentials):
- Expected result:
- Actual HTTP/status/body or browser/resource observation:
- Result: Pending / Pass / Fail / Blocked:
- Evidence: sanitized request IDs and artifact links:
- Defect reference, owner, next step:
- Teardown outcome / persistent artifacts:

| Date | Case records | Checklist / acceptance summary |
| --- | --- | --- |
| 2026-10-05 | Pending | Pending |
| 2026-10-06 | Pending | Pending |
| 2026-10-07 | Pending | Pending |
