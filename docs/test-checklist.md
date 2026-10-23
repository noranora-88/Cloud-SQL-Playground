# Whole-system demo checklist — 5–7 October 2026

Test host: Person 3. Updated: 2026-10-02 (Asia/Bangkok).
Baseline: main at `1129960`; all daily results below are pending.
Detailed cases, account assumptions, and evidence instructions: [test plan](per3-demo-test-plan-2026-10-05-07.md).

## Environment and evidence

The reported team account is `540712150684`, `us-east-1`, API `https://68wnttcz0k.execute-api.us-east-1.amazonaws.com`. Confirm these and the real frontend URL before each live run. The original account `952849245929` is not the assumed integration target.

Use two owner-designated disposable seeded accounts; student1/student2 are examples, not permission to reset someone else's playground. Confirm no existing session before a destructive lifecycle run. Record evidence in this file's daily notes, with links to sanitized artifacts and the detailed case record in the test plan.

PRs #17/#18/#20 are merged and the login contract is email/password → token/role/user_id/expires_at. Person 1 reports 22/22 API checks and later manual/scheduled cleanup in Issue #21. These historical results do not fill the daily columns. As of 2026-10-02 the current frontend, cache settings, DRY_RUN, and schedule were unconfirmed. Update 2026-10-23: 607space reports the frontend deployed on S3 and Cleanup ENABLED at `rate(5 minutes)`, `DRY_RUN=false`, `IDLE_MINUTES=30` (not verified by the team); verify cache settings separately. The daily results below are unchanged. PR #23 registration is parked.

## Daily demo flow

All rows below require the confirmed live AWS environment in account `540712150684` unless the team records a replacement account. A mock rehearsal may be recorded separately, but cannot pass a live row.

| Plan ID | Test | Expected result | 5 Oct | 6 Oct | 7 Oct |
| --- | --- | --- | --- | --- | --- |
| BR-01 | Browser login from real frontend | POST /auth/login 200; app opens; trusted 12-hex user ID | Pending | Pending | Pending |
| BR-02 | Browser preflight and protected request | Gateway OPTIONS normally 204; Authorization/Content-Type allowed; response readable without CORS errors | Pending | Pending | Pending |
| DM-01 | Create playground | POST /session 201 on a confirmed empty account; personal schema/role | Pending | Pending | Pending |
| DM-02 | Import school and inspect metadata | 200; students 50, enrollments 150; personal tables visible | Pending | Pending | Pending |
| DM-03 | Valid SELECT and EXPLAIN | 200; expected rows, execution_time_ms, explain data | Pending | Pending | Pending |
| DM-04 | Syntax error | 400 with readable error; no credentials; app remains usable | Pending | Pending | Pending |
| DM-05 | Blocked administrative SQL | DROP DATABASE fixture rejected with 403 before execution | Pending | Pending | Pending |
| DM-06 | Public-schema protection | DROP SCHEMA public CASCADE denied; shared objects unchanged; normally 400 / PostgreSQL 42501 if permissions reject it | Pending | Pending | Pending |
| DM-07 | Query history | 200; recent statements belong to current user | Pending | Pending | Pending |
| DM-08 | Export CSV | Download matches the displayed columns and rows; unavailable UI is Blocked | Pending | Pending | Pending |
| DM-09 | Share snapshot | Create 201; public read 200; documented snapshot fields, no credentials | Pending | Pending | Pending |
| DM-10 | Natural idle expiry | With owner-prepared real cleanup: session record, schema/role, and user secret removed; GET /session 404 | Pending | Pending | Pending |
| ISO-01–03 | Two-user identity and SQL isolation | Users see only personal data; cross-user reads/writes denied; other user's data survives cleanup | Pending | Pending | Pending |
| DM-11 | Explicit teardown | DELETE /session 200; subsequent GET 404; owner verifies resources absent | Pending | Pending | Pending |

## Daily security regression

Repeat SEC-01–07 and BR-03 from the plan each day, recording each individual case there.

- Missing token rejected with 401; malformed/expired/wrong-key/unsigned tokens expected 403 through Gateway, with actual mapping recorded.
- Wrong email and wrong password return the same generic 401 body.
- Query/header/body user IDs cannot replace the token owner's identity.
- Browser storage and shared logs contain no password or exposed token values; storage policy is recorded.
- Confirm student role flags `NOSUPERUSER NOCREATEDB NOCREATEROLE` from owner evidence.
- GET /session without a record is 404; 409 means busy/unavailable and is not proof of an empty account.

## Idle-expiry condition

If DRY_RUN is true or the schedule is DISABLED, mark DM-10 **Blocked (configuration)**. Person 1 owns any later configuration change. Natural expiry must wait past expires_at and the schedule interval; do not backdate last_active_at or manually invoke Cleanup and call that a natural idle test. The current code deletes the DynamoDB record, rather than leaving status DELETED.

## Daily notes

Use Pass, Fail, Blocked, or Pending. Each run must identify the case ID and supporting evidence; do not copy historical passing counts into these notes.

| Date (Asia/Bangkok) | Account / region / API / frontend / commit | Tester | Summary and artifact links | Bug references |
| --- | --- | --- | --- | --- |
| 2026-10-05 | Pending confirmation | Person 3 | Pending | — |
| 2026-10-06 | Pending confirmation | Person 3 | Pending | — |
| 2026-10-07 | Pending confirmation | Person 3 | Pending | — |
