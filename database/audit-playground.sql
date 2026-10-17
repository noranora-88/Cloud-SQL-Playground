-- Read-only psql audit for one 12-character lowercase hex user ID.
-- Run with: psql -X -v ON_ERROR_STOP=1 -v user_id=<uid> -f database/audit-playground.sql
-- Uses the caller's existing connection; never prints passwords or secret values.

\set ON_ERROR_STOP on
\if :{?user_id}
\else
\echo 'Set -v user_id=<12 lowercase hex characters>'
SELECT 1 / 0 AS missing_user_id;
\endif

SELECT :'user_id' ~ '^[0-9a-f]{12}$' AS valid_user_id \gset
\if :valid_user_id
\else
\echo 'Invalid user_id: expected 12 lowercase hex characters'
SELECT 1 / 0 AS invalid_user_id;
\endif

SELECT 'user_' || :'user_id' AS schema_name,
       'r_' || :'user_id' AS role_name \gset

BEGIN READ ONLY;

SELECT current_database() AS database_name,
       :'schema_name' AS expected_schema,
       :'role_name' AS expected_role;

SELECT n.oid IS NOT NULL AS schema_exists,
       r.oid IS NOT NULL AS role_exists,
       CASE WHEN n.oid IS NOT NULL AND r.oid IS NOT NULL
            THEN has_schema_privilege(r.oid, n.oid, 'USAGE') END AS role_has_usage,
       CASE WHEN n.oid IS NOT NULL AND r.oid IS NOT NULL
            THEN has_schema_privilege(r.oid, n.oid, 'CREATE') END AS role_has_create,
       r.rolconfig AS role_settings
FROM (SELECT 1) AS probe
LEFT JOIN pg_namespace AS n ON n.nspname = :'schema_name'
LEFT JOIN pg_roles AS r ON r.rolname = :'role_name';

SELECT 'students' AS table_name,
       to_regclass(format('%I.%I', :'schema_name', 'students')) AS relation
UNION ALL
SELECT 'enrollments',
       to_regclass(format('%I.%I', :'schema_name', 'enrollments'));

SELECT format(
    'SELECT %L AS table_name, count(*) AS row_count FROM %I.%I;',
    table_name, :'schema_name', table_name
)
FROM (VALUES ('students'), ('enrollments')) AS expected(table_name)
WHERE to_regclass(format('%I.%I', :'schema_name', table_name)) IS NOT NULL
\gexec

COMMIT;
