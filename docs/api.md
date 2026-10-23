# Cloud SQL Playground API

Contract for the routes deployed on API Gateway HTTP API `68wnttcz0k` (us-east-1).
Answers Issue #8.

**Status of this document.** Updated against `main` at `799a587`, including the session
lease and cleanup code from PR #25 and the missing-session fix from PR #27. The route list
follows the API Gateway route table posted in Issue #16. Most response details below were
read from source rather than live calls across every endpoint. The infra owner reported live
checks of login, session creation/status/deletion, schema metadata, upload URL, and query
execution. They reported deploying the PR #25 Router and Cleanup from one package (CodeSha256
`FIDA5ElJJAYUlLJU9AnKDG38ZZx8hIZIFopZtHlq0ck=`), with Cleanup in dry-run mode and its
schedule disabled. They later reported deploying the PR #27 Router fix (CodeSha256
`1Wg4iOqqAk20YsJr/63tYQF6gHG964CuSISYlpOaFh0=`) and a 22-step API rerun; see
[`e2e-live-test-results.md`](e2e-live-test-results.md). These AWS results have not been
independently verified here. Dataset, history, and share responses
were inspected from source. Re-check a deployed Lambda before relying on an exact field.

Base URL: `https://68wnttcz0k.execute-api.us-east-1.amazonaws.com`

## Conventions

- All request and response bodies are JSON. CORS is configured on the API itself (API Gateway
  answers preflight `OPTIONS` for every route with `204`): origins `*`, methods
  `GET, POST, PUT, DELETE, OPTIONS`, headers `authorization, content-type, x-user-id`,
  credentials not allowed. In addition, `POST /auth/login` Lambda explicitly handles `OPTIONS`
  returning `200 {}`.
- Every route is served by one router Lambda, `test-infra-lambda` (`app.lambda_handler`),
  which dispatches on the path.
- Timestamps (`created_at`, `last_active_at`, `executed_at`, `expires_at`) are Unix seconds.
- Example values (ids, names, timestamps, column names, rows) are illustrative. Field names,
  status codes and types come from the code.

### Authentication and user identity

- Public routes: `GET /health`, `POST /auth/login`, `GET /api/playground/share`.
- All other routes need `Authorization: Bearer <JWT>` from `POST /auth/login`. The Lambda
  authorizer verifies the token; without a valid token API Gateway answers `401`
  (or `403` for a bad token, as expected from direct authorizer tests).
- `user_id` is **never** taken from the client. Handlers read it from the verified token
  (`requestContext.authorizer.lambda.user_id`). Query, header (`X-User-Id`) and body values
  named `user_id` are ignored. The format is 12 lowercase hex characters. Details are in
  `docs/authorizer-identity.md` (merged into `main` via PR #18).

### Error response shapes

The handlers do **not** yet share one error format. Clients currently see four shapes:

| Shape | Used by |
|---|---|
| `{"error": {"code": "BAD_REQUEST", "message": "..."}}` | `POST /auth/login` and Router errors such as `409 SESSION_UNAVAILABLE` (helper `shared/response.err`) |
| `{"error": "message"}` | `/session`, `/upload-url`, `/api/schema/metadata`, `/api/playground/share`, most 400/401/405 |
| `{"status": "error", "message": "..."}` | 500 from `/datasets/import` and `/api/dataset/reset` |
| `{"status": "error", "error": "...", "code": "...", ...}` | `/api/query/execute` |

Proposal for the team (needs a decision, not implemented): use the first shape everywhere.

A `500` from `/session`, `/upload-url`, the dataset routes, `/api/schema/metadata` and
`/api/query/execute` does not carry the exception text. Its message is
`Internal error (request ID <id>)`, where `<id>` is the Lambda request ID. The exception is in the
Router's CloudWatch log under that ID.

## Route summary

| Method and path | Auth | Handler | Purpose |
|---|---|---|---|
| `GET /health` | none | `app.py` | Liveness check |
| `POST /auth/login` | none | `lambdas.login.app.handler` | Verify credentials, issue JWT |
| `POST /auth/renew` | JWT | same | Explicit continuation with a still-valid token: returns a replacement during its final five minutes (earlier calls return the same token), up to the 24-hour session cap |
| `POST /session` | JWT | `lambdas.session.lambda_function` | Create the caller's playground (its own database and role) |
| `GET /session` | JWT | same | Get playground status |
| `DELETE /session` | JWT | same | Delete playground |
| `POST /upload-url` | handler (see note) | same | Presigned S3 upload URL |
| `GET /datasets` | JWT | `lambdas.dataset.handler` | List available datasets |
| `POST /datasets/import` | JWT | same | Import a dataset into the caller's `workspace` schema |
| `POST /api/dataset/reset` | JWT | same | Replace the caller's database with a fresh copy and import a dataset |
| `GET /api/schema/metadata` | JWT | `lambdas.schema.handler` | Tables, columns, keys for the ER diagram |
| `POST /api/query/execute` | JWT | `lambdas.query.handler` | Run a SQL statement |
| `GET /api/query/history` | JWT | same | Last executed statements |
| `GET /history` | JWT | same | Alias of `/api/query/history` |
| `POST /api/playground/share` | JWT | `lambdas.playground.share` | Save a shareable snapshot |
| `GET /api/playground/share?id=` | none | same | Read a shared snapshot |

Note on `POST /upload-url`: the API Gateway route has **no authorizer** (`NONE` in the route
table posted in Issue #16). Identity is checked inside the handler instead: it reads the
authorizer context if present, otherwise decodes the `Authorization: Bearer <JWT>` header
itself, and returns `401` if no `sub` can be derived. Clients still send the same header as
for the other protected routes. `OPTIONS /upload-url` is also `NONE` so that browser
preflight works.

Older names that appear in earlier docs (`/api/playground/create`, `/api/session`,
`/login`, `/api/upload-url`, `/api/dataset/import`, `/api/datasets`, `/schema`,
`/query`, `/share`, `/reset`) are **not** routes. Use the paths above.

## Auth

### `POST /auth/login`

Request:

```json
{ "email": "student1@test.com", "password": "<password>" }
```

`200`:

```json
{
  "token": "<JWT>",
  "role": "student",
  "user_id": "0123456789ab",
  "expires_at": 1790713454
}
```

`400` `{"error":{"code":"BAD_REQUEST","message":"email and password are required"}}`
`401` `{"error":{"code":"UNAUTHORIZED","message":"Incorrect email or password"}}`

Preflight: HTTP `OPTIONS` requests sent to `/auth/login` are handled directly by the Lambda,
returning `200` with `{}` body (in addition to API Gateway preflight `204`).

## Session

The playground is the caller's own PostgreSQL database `stu_<user_id>`, with a login role of the
same name. The caller works in its schema `workspace`; the read-only shared samples
(`sample_school`, `sample_shop`, `sample_company`) are in the same database. A caller cannot
connect to another caller's database.
The Router holds a per-user lease while a protected request uses the playground. A concurrent
request or a session being deleted returns `409` with
`{"error":{"code":"SESSION_UNAVAILABLE","message":"Playground unavailable or busy; retry shortly"}}`.
A caller with no playground record gets `404` `{"error":"No active playground found"}` from the
Router on every route that needs one (query execute, dataset import and reset, schema metadata,
`DELETE /session`), the same body as `GET /session`. `POST /session` creates the playground.

While `POST /session` is creating a playground its record has the status `CREATING`. Until the
record is `ACTIVE`, a second `POST /session` and every route that needs the playground return
`409 SESSION_UNAVAILABLE`, and `GET /session` returns `404`. So two `POST /session` requests sent
at the same moment create one playground: one request answers `201` and the other `409`, and a
retry then answers `200`. If the creating request dies, the next `POST /session` sent more than
60 seconds after it started takes the record over and finishes the creation. If the user does not
come back, the scheduled Cleanup removes the record and what the dead request had created.
`GET /datasets` and query history do not acquire this lease. POST requests that use the
playground refresh `last_active_at`. The scheduled cleanup is a separate Lambda and is not
an HTTP route.

### `POST /session`

No body. A newly created playground normally returns `201`; an existing one normally
returns `200` (see timestamp quirk below).

```json
{
  "user_id": "0123456789ab",
  "database_name": "stu_0123456789ab",
  "schema_name": "workspace",
  "status": "ACTIVE",
  "created_at": 1790700000,
  "last_active_at": 1790700000,
  "idle_minutes": 30,
  "expires_at": 1790701800,
  "warning_at": 1790701500,
  "server_time": 1790700000
}
```

The code chooses `201` whenever `created_at == last_active_at`. The Router now refreshes
`last_active_at` during `POST /session`, so a repeated call usually returns `200`, but a
repeat within the same Unix second may still return `201`. Do not infer creation solely
from this status. `expires_at` is `last_active_at + idle_minutes * 60`; `warning_at` is
normally five minutes before expiry. `server_time` lets clients account for clock skew.

Errors: `400` invalid `user_id` format, `401` no identity, `409` unavailable or busy,
`500` `{"error": "..."}`.

### `GET /session`

`200` same body as above. A missing record returns `404`
`{"error":"No active playground found"}`. A busy or deleting session returns
`409 SESSION_UNAVAILABLE` before the session handler runs.

### `DELETE /session`

`200`:

```json
{ "status": "DELETED", "actions": ["schema_dropped", "secret_deleted", "dynamo_deleted"] }
```

The action list is fixed and appears only after all three steps succeed. A failure returns
`500` with `{"error":"..."}` instead of a partial-success `200`; the record remains for
retry if resource cleanup failed. A busy or deleting session returns `409` before deletion;
a missing one returns `404` `{"error":"No active playground found"}`.

### `POST /upload-url`

Request (both optional):

```json
{ "filename": "dataset.csv", "content_type": "text/csv" }
```

`200`:

```json
{
  "upload_url": "https://<presigned S3 PUT url>",
  "s3_key": "uploads/0123456789ab/dataset.csv",
  "expires_in_seconds": 300
}
```

`405` for methods other than `POST`.

## Datasets

### `GET /datasets`

`200`:

```json
{
  "status": "success",
  "datasets": [
    {
      "dataset_id": "school",
      "name": "...",
      "description": "...",
      "tables": ["instructors", "courses", "students", "enrollments"],
      "level": "easy",
      "row_counts": { "instructors": 12, "courses": 20, "students": 50, "enrollments": 240 },
      "exercises": [
        {
          "id": "school-01", "level": 1, "title": "...", "prompt": "...",
          "skills": ["WHERE", "ORDER BY"], "hint": "...",
          "solution": "SELECT name, major FROM students WHERE year = 1 ORDER BY name;"
        }
      ]
    }
  ]
}
```

Three datasets, easiest first: `school` (`easy`, 4 tables), `shop` (`medium`, 5 tables: `customers`,
`products`, `orders`, `order_items`, `payments`) and `company` (`hard`, 5 tables: `departments`,
`employees`, `payroll`, `projects`, `project_assignments`). `tables` is in import order and
`row_counts` has one entry per table. `level` of a dataset is `easy`, `medium` or `hard`; `level`
of an exercise is 1, 2 or 3. Each dataset has 10 exercises; `title`, `prompt` and `hint` are Thai,
and `solution` is one SQL statement that `POST /api/query/execute` accepts. Answers are not
checked by the API.

The list comes from the manifests packaged with the Lambda (`datasets/<id>/dataset.json`), not
from S3. `500` `{"status":"error","message":"..."}` if a manifest is invalid. The handler itself
does not check the token; API Gateway does.

### `POST /datasets/import`

Request (`dataset_id` optional, default `school`). `school` also accepts `academic_records`
and `students`; `shop` also accepts `ecommerce` and `store`; `company` has no alias. Any other
value returns `400` `{"error":"Unknown dataset_id; use one of: school, shop, company"}` and
changes nothing.

```json
{ "dataset_id": "school" }
```

`200`:

```json
{
  "status": "success",
  "scope": "personal (schema: workspace)",
  "dataset_id": "school",
  "message": "Dataset 'school' imported successfully",
  "rows_imported": { "instructors": 12, "courses": 20, "students": 50, "enrollments": 240 }
}
```

`rows_imported` is the `SELECT COUNT(*)` of each table after the insert and equals `row_counts`
from `GET /datasets`. The dataset is imported in one transaction: tables of the dataset are
dropped (`DROP TABLE ... CASCADE`, which also drops the caller's views on them), re-created with
the column types of the manifest, filled, and given their primary and foreign keys. If any step
fails, nothing changes and the response is `500`. Tables of other datasets and the caller's own
tables stay. If the caller owns a view, sequence or type with the name of one of the dataset's
tables, the import fails with `500` and changes nothing; a reset clears it. The CSV files of one import all come from one place: the data bucket under
`datasets/v<version>/<dataset_id>/` when every table is there and matches the manifest,
otherwise the files packaged with the Lambda.

Errors: `400` unknown `dataset_id`, `401` `{"error": "..."}`, `500`
`{"status":"error","message":"..."}`.

### `POST /api/dataset/reset`

Same request as import. Drops the caller's database, creates a fresh copy from the template
(the role, its password and the shared samples stay), re-imports the dataset and adds keys. `200`:

```json
{
  "status": "success",
  "message": "Playground database has been reset successfully",
  "schema": "workspace",
  "dataset_id": "school",
  "tables_restored": ["instructors", "courses", "students", "enrollments"],
  "rows_imported": { "instructors": 12, "courses": 20, "students": 50, "enrollments": 240 }
}
```

Errors: `400` unknown `dataset_id`, `500` `{"status":"error","message":"..."}`. Destructive: all
of the caller's tables are lost. The `dataset_id` is checked and the dataset files are read before
the database is dropped, so a `400`, or a `500` because a file could not be read, leaves the tables
as they were. The database is replaced before the import, so a `500` that happens after that
leaves the caller with an empty `workspace`, or with no database at all if the Lambda stopped
between dropping and creating it (every request then fails until the next reset); a second
reset repairs both. A playground record made before each caller had its own database (no
`database_name`) is treated as missing: `GET /session` answers `404` and `POST /session`
removes the old schema, role and secret and creates the playground again.

## Schema metadata

### `GET /api/schema/metadata`

`200` (for the ER diagram):

```json
{
  "schema": "workspace",
  "user_id": "0123456789ab",
  "tables": [
    {
      "name": "students",
      "columns": [
        { "name": "id", "type": "integer", "nullable": false, "default": null, "is_primary_key": true }
      ]
    }
  ],
  "relationships": [
    {
      "from_table": "enrollments", "from_column": "student_id",
      "to_table": "students", "to_column": "id", "constraint_name": "..."
    }
  ],
  "total_tables": 2
}
```

Errors: `400` invalid `user_id`, `401`, `405` for non-GET, `500`
`{"error":"Failed to retrieve schema metadata: Internal error (request ID ...)"}`.

## Queries

### `POST /api/query/execute`

Request (`sql` or `query`; `explain` optional, only applied to `SELECT`/`WITH`):

```json
{ "sql": "SELECT * FROM students LIMIT 5", "explain": false }
```

`200`:

```json
{
  "status": "success",
  "command": "SELECT",
  "columns": ["id", "name"],
  "rows": [[1, "..."]],
  "row_count": 5,
  "total_rows": 5,
  "truncated": false,
  "rows_affected": null,
  "execution_time_ms": 3.21,
  "schema": "workspace"
}
```

At most 1000 rows are returned. A statement whose first keyword is `SELECT`, `WITH`, `VALUES` or
`TABLE` (after any leading comments or brackets) is read through a cursor that stops after 1001
rows, so a larger result is cut with `truncated: true` and `total_rows: null` (the total is not
known). Because the cursor stops there, the rest of the statement is not evaluated: side effects
of functions called per row and `FOR UPDATE` locks apply to the fetched rows only. Any other
statement, and one PostgreSQL will not open a cursor for (a data-modifying `WITH`,
`SELECT ... INTO`), runs directly and its rows are all read before being cut at 1000, with
`total_rows` set; this includes `INSERT/UPDATE/DELETE ... RETURNING`. `row_count` is the number of
rows in `rows`.

The rows are also cut by size. When the JSON of the rows is larger than 2 MB, `rows` holds only
the leading rows that fit, with `truncated: true`; it is empty if the first row alone is larger.
`total_rows` keeps the meaning above. The size limit is applied after the rows are read, so it
protects the response, not the memory of the Lambda.

`rows_affected` is the count PostgreSQL reports for a statement that returns no rows: `INSERT`,
`UPDATE`, `DELETE` and `MERGE` without `RETURNING`, and also `CREATE TABLE AS` and
`SELECT ... INTO`. It is `null` for statements that return rows and for statements without a
count, such as `CREATE TABLE`.

With `explain: true` the body also has an `explain` field: the plan from PostgreSQL
`EXPLAIN (FORMAT JSON)`. It holds estimates only; the statement is not run a second time to
measure it. It is the plan of the statement as written; the cursor that fetches the rows can
be planned differently (no parallel workers, tuned for the first rows). Each run is appended to
the query history, where `row_count` is the rows returned (1000 when cut) or, for a data
change, the rows affected. Only one SQL statement is accepted per request: several commands
separated by `;` return `400` with PostgreSQL code `42601` (`cannot insert multiple commands into a
prepared statement`). Empty statements in front of the statement (a leading `;`) are ignored.

One request has a time budget of 10 seconds for all the database work on its statement: the plan
for `explain`, opening the cursor and fetching the rows. When the budget is spent the answer is
`408`. Before each of those steps the server sets PostgreSQL `statement_timeout` to what is left
of the budget, so `SHOW statement_timeout` returns a value below 10 s, and a function that
changes the setting does not remove the limit.

| Status | Body | Cause |
|---|---|---|
| `400` | `{"error": "Invalid JSON body"}` / `{"error": "SQL statement is required"}` | Bad request |
| `400` | `{"status":"error","error","code","position","detail","hint"}` | PostgreSQL error (syntax, missing table) |
| `403` | `{"status":"error","error":"Security check failed: Operation not permitted in playground sandbox"}` | Blocked statement (`ALTER SYSTEM`, `DROP/CREATE DATABASE`, `CREATE/ALTER/DROP ROLE`, `ALTER USER`, `GRANT`, `REVOKE`, `SET/RESET ROLE`) |
| `408` | `{"status":"error","error":"Query execution cancelled: 10s statement timeout exceeded","code":"57014"}` | The 10 s time budget of the request is spent |
| `500` | `{"status":"error","error":"Internal error (request ID ...)"}` | Unexpected error; the history entry gets the same text |

### `GET /api/query/history` and `GET /history`

Optional query `limit` (default 30; at most 30 entries are stored, newest first).

```json
{
  "status": "success",
  "user_id": "0123456789ab",
  "count": 1,
  "history": [
    {
      "query_id": "a1b2c3d4",
      "sql": "SELECT 1",
      "executed_at": 1790700100,
      "execution_time_ms": 1.5,
      "status": "SUCCESS",
      "row_count": 1
    }
  ]
}
```

`status` is `SUCCESS`, `ERROR` or `BLOCKED`; failed entries also have `error` (max 200
characters). A non-numeric `limit` is not validated.

## Sharing

### `POST /api/playground/share`

Request (`sql` or `query` required):

```json
{ "sql": "SELECT * FROM students", "dataset_id": "school", "title": "My query", "description": "" }
```

`201`:

```json
{
  "status": "success",
  "share_id": "a1b2c3d4",
  "share_url": "https://68wnttcz0k.execute-api.us-east-1.amazonaws.com/api/playground/share?id=a1b2c3d4",
  "created_by": "0123456789ab",
  "title": "My query",
  "dataset_id": "school",
  "created_at": 1790700200
}
```

Errors: `400` (`Invalid JSON body`, `SQL statement is required to share`), `401`, `500`
`{"error":"Failed to create share link"}`. Defaults: `dataset_id` `default`, `title`
`Untitled Playground`.

### `GET /api/playground/share?id=<share_id>`

Public. `200`:

```json
{
  "status": "success",
  "share_id": "a1b2c3d4",
  "title": "My query",
  "description": "",
  "sql": "SELECT * FROM students",
  "dataset_id": "school",
  "created_by": "0123456789ab",
  "created_at": 1790700200
}
```

`400` if `id` (or `share_id`) is missing, `404` `{"error":"Shared playground '<id>' not found"}`.
The response exposes the creator's `user_id` to anyone who has the link.

## Not part of the API

The temporary `/seed` route that created demo users was removed from `app.py` in `cbf66bd`
and is not an API Gateway route. Demo users are seeded from the command line with
`python seed_users.py` (see `INFRA_INTEGRATION_REPORT.md`, section 9).
