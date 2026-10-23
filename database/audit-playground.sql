-- Read-only psql audit for one 12-character lowercase hex user ID.
-- Each playground is its own database, so connect to that database (stu_<uid>) as the master:
--   psql -X -v ON_ERROR_STOP=1 -v user_id=<uid> -d stu_<uid> -f database/audit-playground.sql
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

SELECT 'stu_' || :'user_id' AS tenant_name \gset

BEGIN READ ONLY;

SELECT current_database() AS database_name,
       current_database() = :'tenant_name' AS connected_to_the_tenant_database,
       :'tenant_name' AS expected_role;

-- The role exists, only it may connect (not PUBLIC), and it may use and create in workspace.
SELECT r.oid IS NOT NULL AS role_exists,
       CASE WHEN r.oid IS NOT NULL THEN has_database_privilege(r.oid, current_database(), 'CONNECT') END
           AS role_can_connect,
       has_database_privilege('public', current_database(), 'CONNECT') AS everyone_can_connect,
       n.oid IS NOT NULL AS workspace_exists,
       CASE WHEN n.oid IS NOT NULL AND r.oid IS NOT NULL
            THEN has_schema_privilege(r.oid, n.oid, 'USAGE') END AS role_has_usage,
       CASE WHEN n.oid IS NOT NULL AND r.oid IS NOT NULL
            THEN has_schema_privilege(r.oid, n.oid, 'CREATE') END AS role_has_create,
       has_schema_privilege('public', 'public', 'CREATE') AS everyone_can_create_in_public,
       r.rolconfig AS role_settings
FROM (SELECT 1) AS probe
LEFT JOIN pg_namespace AS n ON n.nspname = 'workspace'
LEFT JOIN pg_roles AS r ON r.rolname = :'tenant_name';

-- The tenant's own tables. The tenant owns them, and the master on RDS is not a superuser, so the
-- audit reads the planner's row estimate instead of the tables (-1: never analyzed or vacuumed).
SELECT relname AS table_name, reltuples::bigint AS estimated_rows, pg_get_userbyid(relowner) AS owner
FROM pg_class
WHERE relnamespace = 'workspace'::regnamespace AND relkind IN ('r', 'p')
ORDER BY relname;

-- The read-only shared samples the database was copied with.
SELECT nspname AS shared_schema, obj_description(oid, 'pg_namespace') AS installed_version
FROM pg_namespace
WHERE nspname LIKE 'sample\_%'
ORDER BY nspname;

COMMIT;
