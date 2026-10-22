# Real dataset exercise judge implementation plan

Goal: grade School, Shop and Company answers against the user's current data, without modifying permanent data.

Design decision: a dedicated `POST /api/query/check` receives dataset_id, exercise_id and sql; the server loads the reference from the packaged catalog. No client-provided expected answers. Use the existing user role and lifecycle lease. Copy the dataset's ordinary tables into bounded temporary tables under a repeatable-read snapshot. In a subsequent read-only transaction run the reference and submission in separate savepoints over those same copies. Always roll back and close the connection. PostgreSQL read-only transactions permit changes to temporary tables but reject changes to permanent tables. PREPARE via the extended protocol rejects transaction control and multiple statements.

Read exercises compare complete column-labelled result multisets (duplicates count); explicit ordering exercises also compare order. UPDATE/DELETE compare the resulting contents of every copied table, not just affected row counts. An empty reference or exceeded bounds is inconclusive, not a pass. Grading is practice feedback on the current data, not a tamper-proof exam score. Qualified table names in submissions are not supported; use dataset table names so temporary copies are used. Ordinary Run SQL retains its existing semantics and history.

Implementation steps:
- [ ] Regression tests for result comparison, all 30 references, wrong answers, modified data and rollback safety.
- [ ] Backend checker with authentication, bounded snapshots, one ten-second budget, read-only execution and rollback.
- [ ] Frontend explicit Check answer action, stale verdict invalidation, clear separation from Run SQL and mock fixtures.
- [ ] API/deployment documentation. No AWS deployment in this task; add authenticated API Gateway route during deployment.
- [ ] Run local PostgreSQL integration, backend unit tests, frontend tests/build; independent review; commit/push requested branch and open PR.

Limits: up to 10,000 rows per source table, 2 MiB snapshot/result budget, ten seconds across checking work. Missing tables/columns, empty expected results and unsupported submissions return actionable inconclusive/error feedback. Temporary copies preserve column types but do not copy triggers, defaults or FK constraints; checker compares final data, not production constraint behavior. No automatic progress marks or persisted scores.
