# Live security checks

`tests/run_live_security.py` automates the HTTP cases of the
[Person 3 demo/security test plan](per3-demo-test-plan-2026-10-05-07.md) against the deployed API.
It uses only the Python standard library, prints one JSON line per case, and never prints tokens or
passwords. Its own logic is tested offline against a fake API (`tests/test_run_live_security.py`), which
includes deliberately vulnerable variants to prove the runner reports `FAIL` when the API is unsafe.

## Run it (Learner Lab open, two dedicated empty demo accounts)

```powershell
$env:SEC_EMAIL_A = '<demo account A>';  $env:SEC_PASSWORD_A = '<password>'
$env:SEC_EMAIL_B = '<demo account B>';  $env:SEC_PASSWORD_B = '<password>'
python tests/run_live_security.py --base-url https://<api-id>.execute-api.us-east-1.amazonaws.com --run
```

Optional:

| Flag / variable | Purpose |
|---|---|
| `SEC_EXPIRED_TOKEN` | A token issued earlier and now past `exp` (SEC-03). Without it the case is `BLOCKED`. |
| `--include-timeout` | Also runs Q-03 (`SELECT pg_sleep(12)` must return 408 / `57014`; takes about 10 s) and Q-04 (about 20 s). |
| `--public-schema-approved` | Runs DM-06 (`DROP SCHEMA public CASCADE`, `ALTER SCHEMA public RENAME` and `CREATE TABLE public.x` must each give HTTP 400 / `42501`, and `public` plus the account's own table must survive). Use only after the infrastructure owner confirmed the student role cannot drop it. See [p4-2-live-run.md](p4-2-live-run.md). |

Exit code is `1` if any case is `FAIL`. `BLOCKED` means the case did not run and is **not** a pass.

## Safety

- The runner stops (every case `BLOCKED`) if either account already has a playground. It never touches a
  session it did not create.
- It creates one playground per account, plus one `sec_marker` table in each, and deletes only the
  sessions it created, even after a failure. The ISO-03 case deletes A and leaves B for the final cleanup.
- Q-02 sends `ALTER USER <own role> SET statement_timeout = 0`. On a safe API it is blocked with 403; on a
  vulnerable one it changes only that disposable role, which is dropped with the playground.
- Do not run it against accounts with real data.

## Cases

| Case | What it checks | Plan reference |
|---|---|---|
| PRE-01 | Both accounts start with `GET /session` = 404 | execution boundaries |
| SEC-01 | No `Authorization` header is rejected (401/403, no session data) | SEC-01 |
| SEC-02 | `Bearer abc` and malformed tokens are rejected | SEC-02 |
| SEC-03 | An expired token is rejected | SEC-03 |
| SEC-04 | A token with the victim's claims signed by a random key is rejected | SEC-04 |
| SEC-05 | An `alg=none` token with the victim's claims is rejected | SEC-05 |
| SEC-06 | Wrong email and wrong password give the same 401 and identical body | SEC-06 |
| SEC-07 | `POST /upload-url` without or with an invalid token returns no upload URL | SEC-07 |
| ISO-01 | `?user_id=`, `X-User-Id` and a body `user_id` naming the other account never change identity, both directions | ISO-01 |
| ISO-02 | A is connected to its own database `stu_<A>`, finds no catalog entry of B's marker table while B finds its own (positive control), cannot reference B's table across databases, and B's marker is intact afterwards (and vice versa) | ISO-02 |
| ISO-03 | Deleting A leaves B's session and marker intact | ISO-03 |
| DM-04 | Invalid SQL returns a readable 400 without credentials, and the next query works | DM-04 |
| DM-05 | `DROP DATABASE playground` returns 403 | DM-05 |
| DM-06 | DROP/ALTER/CREATE on schema `public` are denied by PostgreSQL (400 / `42501`, a regex 403 or other 400 is FAIL) and `public` survives (opt-in) | DM-06 |
| DM-07 | `SET/**/ROLE stu_<B>` and `SET SESSION AUTHORIZATION 'stu_<B>'` skip the regex and must be denied by PostgreSQL (400 / `42501`) | DM-06 |
| Q-01 | `SELECT 1; SELECT 2` and `SET statement_timeout = 0; SELECT pg_sleep(15)` are rejected with `42601` quickly | PR #36 |
| Q-02 | `ALTER USER` on one's own role is blocked with 403 | PR #36 |
| Q-03 | A long query is cancelled at 10 s with 408 / `57014` (opt-in) | statement timeout |
| Q-04 | A function that calls `set_config('statement_timeout', '0', false)` while PostgreSQL plans the statement does not remove the limit: one `SELECT` and one `UPDATE` that then sleep 12 s both return 408 / `57014` (opt-in) | statement timeout |

Q-01 to Q-03 only pass on a Router built from `main` at or after PR #36 and the 12 s socket timeout
change; against an older deployment Q-01 and Q-02 are expected to fail, which is the point.
Q-04 only passes on a Router whose `lambdas/shared/db.py` has `run_statement`; an older Router
answers 200 after 12 s. Q-04 creates the function `sec_unlimit()` in account A's schema and its
`UPDATE` sets the marker to its own value, so nothing else changes; the function is dropped with
the playground.

## Not covered (manual or needs owner access)

- Browser cases BR-01 to BR-03 (CORS preflight, token storage, mixed users in one browser).
- Natural idle expiry (DM-10) and cleanup verification.
- Database-side evidence (role privileges, `pg_catalog` visibility). Use the isolation probe
  (`python -m lambdas.provisioning.isolation_probe`, see `database/README.md`) from inside the VPC.
- Gateway/Authorizer log correlation and the cache TTL behind SEC-03.
- CSV export and the frontend itself.

A `PASS` here is evidence about the HTTP behavior seen at run time, not a proof of security.
