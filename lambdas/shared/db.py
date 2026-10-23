"""Shared PostgreSQL connections for local and AWS environments."""

import json
import logging
import os
import re
import ssl
import time
import boto3
from botocore.exceptions import ClientError
import pg8000.native

logger = logging.getLogger(__name__)

# Primary AWS region configuration
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")

STATEMENT_TIMEOUT_SECONDS = 10
STATEMENT_TIMEOUT = f"{STATEMENT_TIMEOUT_SECONDS}s"
# Socket timeout must exceed STATEMENT_TIMEOUT (and stay under the 15 s Router Lambda timeout) so that
# PostgreSQL's 57014 answer arrives before the client gives up and reports a generic 500.
SOCKET_TIMEOUT_SECONDS = 12


def get_sm_client():
    """Create Secrets Manager client with explicit region."""
    return boto3.client("secretsmanager", region_name=AWS_REGION)


PACKAGE_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def tls_context():
    """TLS settings for a new connection, from the environment variable DB_SSL_CA_FILE.

    Not set: None. pg8000 then asks the server for TLS and accepts any certificate, so the
    traffic is encrypted when the server offers TLS but the server is not authenticated. Local
    Docker PostgreSQL has no TLS and needs this.

    Set to a PEM file of trusted CAs (``lambdas/shared/rds-us-east-1-bundle.pem`` for RDS in
    us-east-1): the certificate and the host name are verified, and a server without TLS or with
    another certificate is refused. A relative path is taken from the root of the Lambda package.
    """
    ca_file = os.environ.get("DB_SSL_CA_FILE")
    if not ca_file:
        return None
    return ssl.create_default_context(cafile=os.path.join(PACKAGE_ROOT, ca_file))


def connect(user, password, *, host=None, port=None, database=None):
    """Open a connection; the caller must close it."""
    return pg8000.native.Connection(
        user=user,
        password=password,
        host=host if host is not None else os.environ.get("DB_HOST", "127.0.0.1"),
        port=int(port if port is not None else os.environ.get("DB_PORT", "5432")),
        database=database if database is not None else os.environ.get("DB_NAME", "playground"),
        timeout=SOCKET_TIMEOUT_SECONDS,
        ssl_context=tls_context(),
    )


def validate_user_id(user_id):
    """Reject IDs that do not match the team's naming convention."""
    if not isinstance(user_id, str) or re.fullmatch(r"[0-9a-f]{12}", user_id) is None:
        raise ValueError("user_id must be 12 lowercase hex characters")


# Every tenant has its own database. Its login role and its database share one name, and inside
# the database the tenant works in the schema below.
WORKSPACE_SCHEMA = "workspace"
# Owner-built database that new tenant databases are copied from (read-only shared samples and an
# empty workspace schema); see database/setup_databases.py.
TEMPLATE_DATABASE = "stu_template"
# Name the template is built under before it is renamed to TEMPLATE_DATABASE.
TEMPLATE_STAGING_DATABASE = TEMPLATE_DATABASE + "_next"
# "ins" is reserved for an instructor role that the system does not have yet.
TENANT_PREFIXES = {"student": "stu", "instructor": "ins"}
TENANT_NAME_RE = re.compile(r"(?:stu|ins)_[0-9a-f]{12}")
# Before 2026-10-22 a tenant was schema user_<uid> and role r_<uid> in the master's database.
# drop_playground still removes those, so a server that ran the old design can be cleaned up.
LEGACY_ROLE_RE = re.compile(r"r_[0-9a-f]{12}")


def tenant_name(user_id, kind="student"):
    """Return the name of a tenant's login role, which is also the name of its database.

    The name goes into DDL as it is (identifiers cannot be bound as parameters), so the ID is
    checked first. The prefix says what kind of account it is; the ID itself says nothing about
    the person, because every tenant can read the names of all roles and databases.
    """
    validate_user_id(user_id)
    return f"{TENANT_PREFIXES[kind]}_{user_id}"


def read_secret(secret_id):
    """Read a JSON secret from AWS Secrets Manager."""
    sm = get_sm_client()
    response = sm.get_secret_value(SecretId=secret_id)
    return json.loads(response["SecretString"])


def create_user_secret(user_id, password):
    """Store a playground user's database credentials idempotently.
    
    Validates user_id format. If the secret already exists (e.g. from an incomplete
    cleanup or Lambda retry), it updates the secret value with put_secret_value
    instead of raising ResourceExistsException to ensure retry resilience.
    """
    name = tenant_name(user_id)
    sm = get_sm_client()
    secret_name = f"sqlpg/pg/{user_id}"
    secret_payload = json.dumps({
        "username": name,
        "database": name,
        "password": password
    })
    
    try:
        res = sm.create_secret(
            Name=secret_name,
            SecretString=secret_payload
        )
        return res["ARN"]
    except ClientError as e:
        if e.response["Error"]["Code"] == "ResourceExistsException":
            sm.put_secret_value(
                SecretId=secret_name,
                SecretString=secret_payload
            )
            desc = sm.describe_secret(SecretId=secret_name)
            return desc["ARN"]
        raise e


def delete_user_secret(secret_arn):
    """Remove a newly created user secret during rollback."""
    sm = get_sm_client()
    sm.delete_secret(
        SecretId=secret_arn,
        ForceDeleteWithoutRecovery=True,
    )


def apply_session_limits(conn, user_id):
    """Re-assert the per-session limits on a fresh connection.

    A role may rewrite its own defaults (ALTER USER ... SET statement_timeout = 0),
    so the role-level settings from create_playground are not enough on their own.
    """
    validate_user_id(user_id)
    conn.run(f"SET statement_timeout = '{STATEMENT_TIMEOUT}'")
    conn.run(f"SET search_path = {WORKSPACE_SCHEMA}")


def run_single_statement(conn, sql):
    """Run exactly one statement for untrusted SQL and return its rows (None if no result set).

    pg8000's conn.run(sql) uses the simple query protocol, which executes several
    statements sent together (for example ``SET statement_timeout = 0; SELECT ...``).
    The extended protocol used here makes PostgreSQL reject that with SQLSTATE 42601,
    and it skips pg8000's ``:name`` placeholder parsing, so ``arr[1:2]`` still works.
    """
    conn._context = conn.execute_unnamed(sql, ())
    return conn._context.rows


def statement_deadline(seconds=STATEMENT_TIMEOUT_SECONDS):
    """Return when the time budget of one request's untrusted SQL ends (on the time.monotonic() clock)."""
    return time.monotonic() + seconds


def limit_statement(conn, deadline):
    """Set statement_timeout for the next statement to what is left of the request's budget.

    The limit from apply_session_limits does not hold for a whole session. PostgreSQL reads the
    setting again at every protocol message, and a tenant can change it from inside a statement
    with set_config(). So the limit is set again before each statement that carries tenant SQL.
    The statements of one request share one budget, so together they finish before the Lambda
    timeout.
    """
    remaining_ms = max(1, int((deadline - time.monotonic()) * 1000))  # 0 would switch the limit off
    conn.run(f"SET statement_timeout = {remaining_ms}")


PREPARED_STATEMENT = "playground_statement"
PREPARE_PREFIX = f"PREPARE {PREPARED_STATEMENT} AS "


def run_statement(conn, sql, deadline):
    """Run one untrusted statement inside the request's time budget; return its rows (None if no result set).

    Sent as it is, a SELECT, INSERT, UPDATE, DELETE or MERGE is planned in the Bind message and
    run in the Execute message. A tenant's IMMUTABLE function is evaluated while the statement is
    planned. If it sets statement_timeout to 0, PostgreSQL stops the running timer when Execute
    starts, and the statement runs with no limit. EXECUTE of a prepared statement plans and runs
    inside one message, so the timer that started before it stays armed to the end.

    PREPARE takes only those five kinds of statement. Any other statement fails the PREPARE
    grammar at its first word (42601) and is sent as it is; PostgreSQL does not plan such a
    statement before the Execute message. A syntax error at a semicolon is not passed on that
    way: ``; SELECT ...`` fails PREPARE, but sent alone it is an ordinary SELECT.
    """
    limit_statement(conn, deadline)
    try:
        run_single_statement(conn, PREPARE_PREFIX + sql)
    except pg8000.exceptions.DatabaseError as exc:
        detail = exc.args[0] if exc.args and isinstance(exc.args[0], dict) else {}
        position = str(detail.get("P") or "")
        offset = int(position) - len(PREPARE_PREFIX) - 1 if position.isdigit() else -1
        if offset >= 0:
            detail["P"] = str(offset + 1)  # position inside the tenant's own SQL
        at_semicolon = offset >= 0 and sql[offset:offset + 1] == ";"
        if detail.get("C") != "42601" or at_semicolon:
            raise
        limit_statement(conn, deadline)
        return run_single_statement(conn, sql)
    limit_statement(conn, deadline)
    return run_single_statement(conn, f"EXECUTE {PREPARED_STATEMENT}")


def run_bounded_statement(conn, sql, deadline, max_rows, max_bytes, row_size):
    """Drain a statement completely while retaining only a bounded prefix of its result.

    RETURNING must execute every write even when the HTTP result is truncated. pg8000's
    native API otherwise accumulates every DataRow before returning. Temporarily wrap its
    DataRow handler to keep the first rows only; continue reading through CommandComplete
    so writes, errors, column metadata and row_count keep their ordinary semantics.
    One incoming protocol row still has to fit in memory. No SQL rewriting is needed.
    """
    data_row = pg8000.core.DATA_ROW
    original = conn.message_types[data_row]
    received, used, full = 0, 2, False  # JSON list brackets

    def receive(data, context):
        nonlocal received, used, full
        received += 1
        if full:
            return
        original(data, context)
        cost = row_size(context.rows[-1]) + (2 if len(context.rows) > 1 else 0)
        if len(context.rows) > max_rows or used + cost > max_bytes:
            context.rows.pop()
            full = True
        else:
            used += cost

    conn.message_types[data_row] = receive
    try:
        rows = run_statement(conn, sql, deadline)
        return rows, received
    finally:
        conn.message_types[data_row] = original


QUERY_CURSOR = "playground_cursor"


def run_read_query(conn, sql, limit, deadline):
    """Run a row-returning query through a cursor and fetch at most ``limit`` rows.

    A plain execute makes the driver read every row into Lambda memory before any limit can
    apply. A cursor leaves the rest of the result on the server. DECLARE plans the query and FETCH
    runs it, so the time limit is set before each of the two (see limit_statement).

    Returns ``(rows, column_names)``. Returns None when PostgreSQL will not open a cursor for the
    statement (a data-modifying WITH, SELECT ... INTO, or SQL that does not plan); the connection
    is then usable again and the caller runs the statement with run_statement, so the user gets
    the ordinary result or error. A statement timeout while planning is not retried that way: the
    budget is spent. That error, and any error while fetching, is the query's own and propagates;
    the caller must close the connection.
    """
    conn.run("BEGIN")
    limit_statement(conn, deadline)
    try:
        run_single_statement(conn, f"DECLARE {QUERY_CURSOR} NO SCROLL CURSOR FOR {sql}")
    except pg8000.exceptions.DatabaseError as exc:
        conn.run("ROLLBACK")
        detail = exc.args[0] if exc.args and isinstance(exc.args[0], dict) else {}
        if detail.get("C") == "57014":  # query_canceled: statement_timeout
            raise
        return None
    limit_statement(conn, deadline)
    rows = run_single_statement(conn, f"FETCH FORWARD {int(limit)} FROM {QUERY_CURSOR}")
    columns = [column["name"] for column in conn.columns or []]
    conn.run("COMMIT")
    return rows or [], columns


def user_conn(user_id):
    """Open a connection as the tenant, to the tenant's own database; the caller must close it."""
    name = tenant_name(user_id)

    if os.environ.get("DB_SECRET_NAME"):
        host = os.environ["DB_HOST"]
        secret = read_secret(f"sqlpg/pg/{user_id}")
        conn = connect(
            user=secret.get("username", name),
            password=secret["password"],
            host=host,
            database=secret.get("database", name),
        )
    else:
        conn = connect(
            user=name,
            password=os.environ["LOCAL_USER_PASSWORD"],
            host=os.environ.get("LOCAL_USER_HOST", "127.0.0.1"),
            port=int(os.environ.get("LOCAL_USER_PORT", "5432")),
            database=name,
        )

    try:
        apply_session_limits(conn, user_id)
    except Exception:
        conn.close()
        raise
    return conn


def master(database=None):
    """Open an admin connection; the caller must close it.

    Without ``database`` it goes to the master's own database (DB_NAME, or LOCAL_MASTER_DATABASE
    locally), where roles and databases are created and dropped. With it, it goes to that
    database, for the work that has to happen inside one tenant database.
    """
    secret_name = os.environ.get("DB_SECRET_NAME")

    if secret_name:
        host = os.environ["DB_HOST"]
        secret = read_secret(secret_name)
        return connect(
            user=secret.get("username", "postgres"),
            password=secret["password"],
            host=host,
            database=database,
        )

    return connect(
        user=os.environ["LOCAL_MASTER_USER"],
        password=os.environ["LOCAL_MASTER_PASSWORD"],
        host=os.environ.get("LOCAL_MASTER_HOST", "127.0.0.1"),
        port=int(os.environ.get("LOCAL_MASTER_PORT", "5432")),
        database=database or os.environ.get("LOCAL_MASTER_DATABASE", "playground"),
    )


# True while everybody (the pseudo-role PUBLIC) may create objects in schema public.
PUBLIC_CAN_CREATE_SQL = "SELECT has_schema_privilege('public', 'public', 'CREATE')"


def close_schema_public(conn):
    """Take CREATE on schema public away from everybody, if anybody still has it.

    A database made on PostgreSQL 15 or later gives nobody that privilege, but one restored from
    an older database keeps the old grant to PUBLIC. It has to be revoked from PUBLIC: a role
    holds it through PUBLIC, so revoking it from the tenant role alone does nothing. The revoke
    needs the owner of the database; any other role gets a notice and no error.

    The schema is left alone when it is closed already, which is the normal case. REVOKE rewrites
    the schema's catalog row even when there is nothing to revoke, and two transactions that do
    that at the same moment fail with "tuple concurrently updated". So when a revoke is needed it
    waits for a transaction-level advisory lock and reads the state again behind it.
    """
    def open_to_public():
        rows = conn.run(PUBLIC_CAN_CREATE_SQL)
        return bool(rows and rows[0][0])

    if not open_to_public():
        return
    conn.run("SELECT pg_advisory_xact_lock(hashtext('sqlpg:close-schema-public'))")
    if open_to_public():
        conn.run("REVOKE CREATE ON SCHEMA public FROM PUBLIC")


DATABASE_EXISTS_SQL = "SELECT 1 FROM pg_database WHERE datname = :name"
ROLE_EXISTS_SQL = "SELECT 1 FROM pg_roles WHERE rolname = :role"
DUPLICATE_DATABASE = "42P04"


def _sqlstate(exc):
    detail = exc.args[0] if exc.args and isinstance(exc.args[0], dict) else {}
    return detail.get("C")


def _create_database(conn, name):
    """Create the tenant database if it is missing, and let only the tenant connect to it.

    ``conn`` is a master connection outside any transaction: CREATE DATABASE cannot run inside one.
    The master owns the database, not the tenant: an owner may grant CONNECT to PUBLIC again,
    which would open the database to every tenant. The copy comes from TEMPLATE_DATABASE when the
    owner has built it, so the shared samples are in it; otherwise from template0, with no samples.

    A new database starts with CONNECT for PUBLIC. It is created with connections switched off and
    opened only after PUBLIC has lost CONNECT, so a Lambda that dies in between leaves a database
    nobody can enter rather than one everybody can.
    """
    if not conn.run(DATABASE_EXISTS_SQL, name=name):
        if conn.run(DATABASE_EXISTS_SQL, name=TEMPLATE_DATABASE):
            template = TEMPLATE_DATABASE
        elif conn.run(DATABASE_EXISTS_SQL, name=TEMPLATE_STAGING_DATABASE):
            # setup_databases is swapping in a new template; a copy now would have no samples.
            raise RuntimeError("The template database is being rebuilt; retry shortly")
        else:
            template = "template0"
            logger.warning("Database %s is missing; %s gets no shared samples", TEMPLATE_DATABASE, name)
        try:
            conn.run(f"CREATE DATABASE {name} TEMPLATE {template} ALLOW_CONNECTIONS false")
        except pg8000.exceptions.DatabaseError as exc:
            if _sqlstate(exc) != DUPLICATE_DATABASE:  # a retry that overlapped the first attempt
                raise
    conn.run(f"REVOKE ALL ON DATABASE {name} FROM PUBLIC")
    conn.run(f"GRANT CONNECT, TEMPORARY ON DATABASE {name} TO {name}")
    conn.run(f"ALTER DATABASE {name} ALLOW_CONNECTIONS true")


def _prepare_workspace(name):
    """Inside the tenant database: close schema public and give the tenant its workspace schema."""
    conn = master(database=name)
    try:
        conn.run("BEGIN")
        close_schema_public(conn)
        conn.run(f"CREATE SCHEMA IF NOT EXISTS {WORKSPACE_SCHEMA}")
        conn.run(f"GRANT USAGE, CREATE ON SCHEMA {WORKSPACE_SCHEMA} TO {name}")
        conn.run("COMMIT")
    except Exception:
        conn.run("ROLLBACK")
        raise
    finally:
        conn.close()


def create_playground(user_id, password=None):
    """Create a tenant: its login role and its own database. Safe to run again.

    The steps cannot share one transaction (CREATE DATABASE runs outside any), so a failure can
    leave part of the tenant behind. Every step checks what exists first, so running this again
    finishes the job, and drop_playground removes whatever part exists.
    """
    name = tenant_name(user_id)
    if password is None:
        password = os.environ["LOCAL_USER_PASSWORD"]
    password_sql = pg8000.native.literal(password)

    conn = master()
    try:
        if conn.run(ROLE_EXISTS_SQL, role=name):
            conn.run(f"ALTER ROLE {name} WITH PASSWORD {password_sql}")
        else:
            conn.run(
                f"CREATE ROLE {name} "
                f"WITH LOGIN PASSWORD {password_sql} "
                "NOSUPERUSER NOCREATEDB NOCREATEROLE "
                "CONNECTION LIMIT 3"
            )
        conn.run(f"ALTER ROLE {name} SET search_path = {WORKSPACE_SCHEMA}")
        conn.run(f"ALTER ROLE {name} SET statement_timeout = '{STATEMENT_TIMEOUT}'")
        _create_database(conn, name)
    finally:
        conn.close()
    _prepare_workspace(name)

    return {
        "database_name": name,
        "schema_name": WORKSPACE_SCHEMA,
        "db_role": name,
    }


def reset_playground(user_id):
    """Give the tenant a fresh copy of its database, keeping its role, password and secret.

    Dropping the database removes everything in it at once, however many objects there are, and
    ends the tenant's open sessions (WITH (FORCE)). The master borrows the tenant role first: a
    role that is not a superuser may only end sessions of roles it is a member of.
    """
    name = tenant_name(user_id)
    conn = master()
    try:
        if not conn.run(ROLE_EXISTS_SQL, role=name):
            raise LookupError(f"No playground role for {user_id}")
        conn.run(f"GRANT {name} TO CURRENT_USER")
        conn.run(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        _create_database(conn, name)
    finally:
        conn.close()
    _prepare_workspace(name)


# Owners of the objects (tables, functions, types, large objects, default privileges) on which a
# role holds privileges in the current database. DROP OWNED revokes those only when run with the
# owner's privileges.
PRIVILEGE_OWNERS_SQL = (
    "SELECT DISTINCT pg_get_userbyid(o.owner) FROM pg_shdepend d"
    " CROSS JOIN LATERAL ("
    " SELECT relowner AS owner FROM pg_class WHERE d.classid = 'pg_class'::regclass AND oid = d.objid"
    " UNION ALL SELECT proowner FROM pg_proc WHERE d.classid = 'pg_proc'::regclass AND oid = d.objid"
    " UNION ALL SELECT typowner FROM pg_type WHERE d.classid = 'pg_type'::regclass AND oid = d.objid"
    " UNION ALL SELECT lomowner FROM pg_largeobject_metadata"
    " WHERE d.classid = 'pg_largeobject'::regclass AND oid = d.objid"
    " UNION ALL SELECT defaclrole FROM pg_default_acl"
    " WHERE d.classid = 'pg_default_acl'::regclass AND oid = d.objid"
    ") o"
    " WHERE d.refclassid = 'pg_authid'::regclass AND d.deptype = 'a' AND d.refobjid = :role::regrole"
    " AND d.dbid = (SELECT oid FROM pg_database WHERE datname = current_database())"
)
# Large-object privileges a role got from someone other than the owner (the owner granted WITH GRANT
# OPTION and the grantee passed it on). DROP OWNED acts as the owner and leaves these in place, so
# each is revoked as its grantor.
LARGE_OBJECT_REGRANTS_SQL = (
    "SELECT l.oid, pg_get_userbyid(a.grantor) FROM pg_largeobject_metadata l"
    " CROSS JOIN LATERAL aclexplode(l.lomacl) a"
    " WHERE a.grantee = :role::regrole AND a.grantor <> l.lomowner"
)
# Databases in which the role still owns something or holds a privilege.
ROLE_DATABASES_SQL = (
    "SELECT DISTINCT d.datname FROM pg_shdepend s JOIN pg_database d ON d.oid = s.dbid"
    " WHERE s.refclassid = 'pg_authid'::regclass AND s.refobjid = :role::regrole"
    " ORDER BY d.datname"
)
# Upper bound per session; with CONNECTION LIMIT 3 this stays under SOCKET_TIMEOUT_SECONDS.
TERMINATE_WAIT_MS = 2000
TERMINATE_SQL = (
    f"SELECT pg_terminate_backend(pid, {TERMINATE_WAIT_MS}) FROM pg_stat_activity WHERE usename = :role"
)


def _other_tenant(name, role_name):
    is_tenant = TENANT_NAME_RE.fullmatch(name) or LEGACY_ROLE_RE.fullmatch(name)
    return is_tenant is not None and name != role_name


def _release_role(role_name, database=None):
    """In one database, revoke what the role was granted and drop what it owns, or change nothing.

    The tenant's own database is gone by then. What can be left elsewhere is privileges that
    another tenant granted to it in that tenant's database, and things it holds in the master's
    database. DROP ROLE refuses a role that still has any (SQLSTATE 2BP01). The master is not a
    superuser on RDS, so it borrows the privileges of each other tenant whose grants it revokes.
    Run without ``database`` it also revokes privileges on shared objects such as databases.
    """
    conn = master(database=database)
    try:
        conn.run("BEGIN")
        owners = {
            row[0] for row in conn.run(PRIVILEGE_OWNERS_SQL, role=role_name)
            if _other_tenant(row[0], role_name)
        }
        regrants = {}
        for oid, grantor in conn.run(LARGE_OBJECT_REGRANTS_SQL, role=role_name):
            if _other_tenant(grantor, role_name):
                regrants.setdefault(grantor, []).append(int(oid))
        borrowed = sorted(owners | set(regrants))
        for tenant in borrowed:
            conn.run(f"GRANT {tenant} TO CURRENT_USER")
        for grantor, oids in sorted(regrants.items()):
            conn.run(f"SET LOCAL ROLE {grantor}")
            conn.run(f"REVOKE ALL ON LARGE OBJECT {', '.join(map(str, oids))} FROM {role_name} CASCADE")
            conn.run("RESET ROLE")
        conn.run(f"DROP OWNED BY {role_name}")
        for tenant in borrowed:
            conn.run(f"REVOKE {tenant} FROM CURRENT_USER")
        conn.run("COMMIT")
    except Exception:
        conn.run("ROLLBACK")
        raise
    finally:
        conn.close()


def drop_playground(user_id):
    """Delete a tenant: its sessions, its database, what it holds elsewhere, and its role.

    Safe to run again, and safe on a tenant that was only partly created. DROP DATABASE removes
    every object in the tenant's database at once, so the number of objects no longer matters.
    A tenant left from the old design (schema and role in the master's database) is removed too,
    in batches when its schema holds more objects than one transaction can lock.
    """
    name = tenant_name(user_id)
    _drop_legacy(user_id)
    conn = master()
    try:
        role_exists = bool(conn.run(ROLE_EXISTS_SQL, role=name))
        if role_exists:
            conn.run(f"GRANT {name} TO CURRENT_USER")  # to end its sessions and act for it
        conn.run(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        if not role_exists:
            return
        conn.run(TERMINATE_SQL, role=name)  # sessions it may have in other databases
        home = conn.run("SELECT current_database()")[0][0]
        elsewhere = [row[0] for row in conn.run(ROLE_DATABASES_SQL, role=name) if row[0] != home]
    finally:
        conn.close()

    for database in elsewhere:
        _release_role(name, database)
    _release_role(name)  # the master's own database, and shared objects

    conn = master()
    try:
        conn.run(f"DROP ROLE IF EXISTS {name}")
    finally:
        conn.close()


# Number of objects a role owns in this database (tables, functions, large objects, ...).
OWNED_COUNT_SQL = (
    "SELECT count(*) FROM pg_shdepend d"
    " WHERE d.refclassid = 'pg_authid'::regclass AND d.refobjid = :role::regrole AND d.deptype = 'o'"
    " AND d.dbid = (SELECT oid FROM pg_database WHERE datname = current_database())"
)
# Kinds of object, as pg_identify_object names them, that the batched drop removes one by one.
# Every name except 'large object' is also valid after DROP.
BATCH_DROP_KINDS = ("table", "view", "materialized view", "sequence", "foreign table",
                    "function", "procedure", "aggregate", "type", "large object")
# Objects per transaction. One table needs about ten locks (indexes, TOAST, row type), and the
# default lock table of PostgreSQL 16 holds 6400.
DROP_BATCH_SIZE = 100
LOCK_TABLE_FULL = "53200"  # out_of_memory: the shared lock table is full


def _drop_batch_sql(role_name):
    """One batch: drop the newest objects the role owns, each in its own subtransaction.

    Newest first, because an object that others depend on is normally older than they are: a
    table is dropped after its views and its inheritance children, so no single DROP has to lock
    thousands of dependents. An object that belongs to another one (the sequence of an identity
    column) is left out; it goes with its owner. A DROP that still fails is skipped, and the
    object is left for a later batch or for the final DROP SCHEMA.
    """
    kinds = ", ".join(f"'{kind}'" for kind in BATCH_DROP_KINDS)
    return (
        "DO $batch$ DECLARE o record; BEGIN"
        " FOR o IN SELECT d.objid, i.type, i.identity FROM ("
        " SELECT s.classid, s.objid FROM pg_shdepend s"
        f" WHERE s.refclassid = 'pg_authid'::regclass AND s.refobjid = '{role_name}'::regrole"
        " AND s.deptype = 'o'"
        " AND s.dbid = (SELECT oid FROM pg_database WHERE datname = current_database())"
        " AND s.classid IN ('pg_class'::regclass, 'pg_proc'::regclass, 'pg_type'::regclass,"
        " 'pg_largeobject'::regclass)"
        " AND NOT EXISTS (SELECT 1 FROM pg_depend x"
        " WHERE x.classid = s.classid AND x.objid = s.objid AND x.deptype = 'i')"
        f" ORDER BY s.objid DESC LIMIT {DROP_BATCH_SIZE}) d"
        " CROSS JOIN LATERAL pg_identify_object(d.classid, d.objid, 0) i"
        f" WHERE i.type IN ({kinds})"
        " LOOP"
        " BEGIN"
        " IF o.type = 'large object' THEN PERFORM lo_unlink(o.objid);"
        " ELSE EXECUTE format('DROP %s IF EXISTS %s CASCADE', o.type, o.identity);"
        " END IF;"
        " EXCEPTION WHEN OTHERS THEN NULL;"
        " END;"
        " END LOOP; END $batch$"
    )


def _drop_owned_in_batches(role_name):
    """Remove what an old-design role owns in the master's database, in small committed batches.

    DROP SCHEMA ... CASCADE locks every object it removes, all in one transaction. A tenant of the
    old design that owns more objects than the lock table holds makes it fail with SQLSTATE 53200.
    Each batch here commits by itself (autocommit, no BEGIN), so the work that is done stays done
    if a later batch or the Lambda times out, and the next attempt continues from there.
    pg_identify_object quotes the names, so a table name chosen by the tenant cannot change the
    DROP statement. The caller has checked that the role exists.
    """
    conn = master()
    try:
        conn.run(f"GRANT {role_name} TO CURRENT_USER")
        batch = _drop_batch_sql(role_name)
        left = conn.run(OWNED_COUNT_SQL, role=role_name)[0][0]
        while left:
            conn.run(batch)
            before, left = left, conn.run(OWNED_COUNT_SQL, role=role_name)[0][0]
            if left >= before:  # what remains is of a kind the batch does not drop
                break
    finally:
        conn.close()


def _drop_legacy_schema(conn, schema, role):
    """DROP SCHEMA ... CASCADE, falling back to batches when one transaction cannot lock it all.

    role is the old-design role that owns the schema's objects, or None when it no longer exists.
    Without a role the objects cannot be found through pg_shdepend, so the error is raised.
    """
    try:
        conn.run(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
    except pg8000.exceptions.DatabaseError as exc:
        if role is None or _sqlstate(exc) != LOCK_TABLE_FULL:
            raise
        _drop_owned_in_batches(role)
        conn.run(f"DROP SCHEMA IF EXISTS {schema} CASCADE")  # a second 53200 is raised


def _drop_legacy(user_id):
    """Remove schema user_<uid> and role r_<uid> of the old design, if the server still has them."""
    validate_user_id(user_id)
    role, schema = f"r_{user_id}", f"user_{user_id}"
    conn = master()
    try:
        role_exists = bool(conn.run(ROLE_EXISTS_SQL, role=role))
        if role_exists:
            conn.run(f"GRANT {role} TO CURRENT_USER")
            conn.run(TERMINATE_SQL, role=role)
        _drop_legacy_schema(conn, schema, role if role_exists else None)
        if not role_exists:
            return
        home = conn.run("SELECT current_database()")[0][0]
        elsewhere = [row[0] for row in conn.run(ROLE_DATABASES_SQL, role=role) if row[0] != home]
    finally:
        conn.close()
    for database in elsewhere:
        _release_role(role, database)
    _release_role(role)
    conn = master()
    try:
        conn.run(f"DROP ROLE IF EXISTS {role}")
    finally:
        conn.close()
