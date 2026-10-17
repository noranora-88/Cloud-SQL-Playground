SELECT current_schema(), current_user, rolsuper, rolcreatedb, rolcreaterole,
    (SELECT count(*) FROM pg_class WHERE relnamespace = current_schema()::regnamespace),
    (SELECT count(*) FROM pg_proc WHERE pronamespace = current_schema()::regnamespace),
    (SELECT count(*) FROM pg_type WHERE typnamespace = current_schema()::regnamespace),
    (SELECT count(*) FROM pg_shdepend
        WHERE refclassid = 'pg_authid'::regclass AND refobjid = current_user::regrole
        AND deptype = 'o' AND (dbid = 0 OR dbid = (SELECT oid FROM pg_database WHERE datname = current_database())))
FROM pg_roles WHERE rolname = current_user
