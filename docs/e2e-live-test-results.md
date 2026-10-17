# Reported live API end-to-end run

This page records the infrastructure owner's reported rerun of
`tests/run_live_e2e.py --run` after PR #27. The run used the API Gateway HTTP API in
`us-east-1` and a dedicated demo account with no starting session. The owner
reported deploying the Router fix to `test-infra-lambda` with CodeSha256
`1Wg4iOqqAk20YsJr/63tYQF6gHG964CuSISYlpOaFh0=`. The repository does not
contain independent AWS output for that deployment; the source of the results
below is the [owner's Issue #21 comment](https://github.com/dewdew978/Cloud-AWS/issues/21#issuecomment-5928830565).

The reported run passed all 22 checks. The request IDs below allow the team to
locate the corresponding API Gateway and Lambda logs. The runner does not print
the account password, JWT, or presigned upload URL.

| Step | HTTP check | Status | API Gateway request ID |
|---:|---|---:|---|
| 1 | `GET /health` | 200 | `EjuJPjYGIAMEagw=` |
| 2 | Wrong password, `POST /auth/login` | 401 | `EjuJYgD6oAMESPg=` |
| 3 | Login, `POST /auth/login` | 200 | `EjuJwg9loAMEaLQ=` |
| 4 | No token, `GET /session` | 401 | `EjuKIjrLoAMESLA=` |
| 5 | No token, `POST /upload-url` | 401 | `EjuKPiM1oAMESWg=` |
| 6 | Empty starting session, `GET /session` | 404 | `EjuKYjWdoAMESUg=` |
| 7 | Create session, `POST /session` | 201 | `EjuKnhbwIAMES7g=` |
| 8 | Active session, `GET /session` | 200 | `EjuLDjtXoAMEazA=` |
| 9 | List datasets, `GET /datasets` | 200 | `EjuLXggeoAMEadQ=` |
| 10 | Import school, `POST /datasets/import` | 200 | `EjuLigd9IAMEaTw=` |
| 11 | Schema metadata, `GET /api/schema/metadata` | 200 | `EjuL4gt2oAMEaUQ=` |
| 12 | Query, `POST /api/query/execute` | 200 | `EjuMKhw8oAMEa6w=` |
| 13 | Explain, `POST /api/query/execute` | 200 | `EjuMgjvAoAMEaRQ=` |
| 14 | Blocked SQL, `POST /api/query/execute` | 403 | `EjuM2hz2IAMESRw=` |
| 15 | Query history, `GET /api/query/history` | 200 | `EjuNFjq4IAMESng=` |
| 16 | Create share, `POST /api/playground/share` | 201 | `EjuNRihYIAMEaRw=` |
| 17 | Public share, `GET /api/playground/share` | 200 | `EjuNcg1GoAMESMg=` |
| 18 | Presigned URL, `POST /upload-url` | 200 | `EjuNnikcIAMEatg=` |
| 19 | Spoofed `X-User-Id`, `GET /session` | 200 | `EjuNwiH9IAMESLQ=` |
| 20 | Reset school, `POST /api/dataset/reset` | 200 | `EjuN_jJmIAMESWg=` |
| 21 | Delete session, `DELETE /session` | 200 | `EjuOhgWXoAMESWA=` |
| 22 | Session gone, `GET /session` | 404 | `EjuO5h-5oAMES1g=` |

The [runner](../tests/run_live_e2e.py) checks response bodies as well as status
codes: the import row counts, schema tables, query rows, share contents,
identity, deletion actions, and the two `404` responses must match its
predicates. The owner's comment supplies the step results, not the raw response
bodies or CloudWatch records. The reported `DELETE /session` status and the
following `404` show the account's API session was removed; they do not by
themselves prove every resource was independently inspected in RDS and Secrets
Manager.

## Reported runs of 13 October 2026

The infrastructure owner reported three more runs on 13 October 2026. They are recorded here as
reported. The comments give totals and some case results; they do not give request IDs or raw
output, and the team has not repeated the runs.

| Run | Reported result | Router at that time | Source |
|---|---|---|---|
| `tests/run_live_e2e.py --run` | 22 of 22 checks passed | Redeployed from `main` that day (CodeSha256 `+H4UTWU66YjpdLNSMlJQO7E3GUWcTZSbE8wLb0eSGO4=`), before PR #45 and PR #46 | [PR #38 comment](https://github.com/dewdew978/Cloud-AWS/pull/38#issuecomment-6141428583) |
| `tests/run_live_security.py --run --include-timeout` | 15 PASS, 0 FAIL, 2 BLOCKED (SEC-03 needs an expired token, DM-06 needs `--public-schema-approved`) | Same deployment | [PR #38 comment](https://github.com/dewdew978/Cloud-AWS/pull/38#issuecomment-6141428583) |
| Isolation probe on RDS, 14 cases | 13 PASS, 1 INFO (P11), 0 FAIL | Same deployment | [PR #38 comment](https://github.com/dewdew978/Cloud-AWS/pull/38#issuecomment-6141428583) |
| Isolation probe on RDS, 18 cases | 17 PASS, 1 INFO (P11), 0 FAIL; the full table is in the comment | Router and Cleanup redeployed after PR #45 | [PR #45 comment](https://github.com/dewdew978/Cloud-AWS/pull/45#issuecomment-6144816327) |

Not covered by these runs: the changes of PR #46 and PR #48 (the Router has not been redeployed
with them), the live case Q-04 and the probe case P19 that PR #48 adds, the cases SEC-03 and
DM-06, the web frontend, and the scheduled cleanup (the owner reported its rule as `DISABLED` and
`DRY_RUN=true` in the same comment).

The owner also reported that the RDS instance uses the parameter group `default.postgres16` with
`rds.force_ssl = 1` ([Issue #43 comment](https://github.com/dewdew978/Cloud-AWS/issues/43#issuecomment-6144210058)). `pg8000` 1.31.5, the version in
`requirements.txt`, asks the server for TLS when `ssl_context` is not passed and does not verify
the server certificate (`pg8000/core.py`), so the Lambda's database connections are encrypted but
the server is not authenticated by certificate.

## Scope and remaining checks

- `POST /upload-url` only obtains and validates a presigned URL. The runner does
  not upload a file to S3 or read it back.
- Dataset import may read S3 or use the bundled CSV fallback. This run does not
  prove which source was used.
- The share record persists after session deletion because there is no delete
  route for it.
- The scheduled Cleanup Lambda, idle timeout, concurrency under load, and the
  frontend were not exercised by these 22 HTTP checks. The infrastructure
  owner previously reported Cleanup in dry-run mode with its EventBridge rule
  disabled; see [PR #25](https://github.com/dewdew978/Cloud-AWS/pull/25).
- The runner uses one account. It does not test cross-tenant database isolation,
  expired or forged JWTs, or browser CORS preflight behavior.

This is evidence of the reported Lab API run, not a production readiness or
load-test certification. Re-run the script with a dedicated empty account when
the Learner Lab is open, and compare its request IDs to the deployed Router
version before relying on the result.
