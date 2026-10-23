"""Two-tenant isolation probe for the playground PostgreSQL server.

It provisions two disposable tenants (fixed probe IDs), each with its own database,
attempts to reach the other tenant (log in to its database, find its objects or
their definitions, escalate privileges) as each tenant's own role, records what
PostgreSQL answered, then drops the tenants. The third probe ID is not created; it
stays in the list so that --cleanup-only also removes it if an older run left it.
Passwords are generated in memory and never printed. Nothing outside the probe IDs
is created or dropped.

Local (Docker PostgreSQL, see database/README.md for the environment variables):
    python -m lambdas.provisioning.isolation_probe --run

Remote database: run from inside the VPC, for example as a Lambda direct invoke
with handler ``lambdas.provisioning.isolation_probe.lambda_handler`` and the
payload ``{"confirm": "RUN_ISOLATION_PROBE"}``. The Lambda needs the same
environment variables as the Router (DB_HOST, DB_SECRET_NAME, AWS_REGION).
"""

import argparse
import json
import os
import secrets
import sys

from pg8000.exceptions import DatabaseError
from pg8000.native import identifier

from lambdas.shared import db

PROBE_IDS = ("0badc0de0001", "0badc0de0002", "0badc0de0003")
CONFIRM = "RUN_ISOLATION_PROBE"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
DENIED = "42501"  # insufficient_privilege


def sqlstate(exc):
    """Return the SQLSTATE of a pg8000 DatabaseError, or None."""
    arg = exc.args[0] if exc.args else None
    return arg.get("C") if isinstance(arg, dict) else None


def attempt(conn, sql, **params):
    """Run sql; return None if it succeeded, else the SQLSTATE it failed with."""
    try:
        conn.run(sql, **params)
    except DatabaseError as exc:
        return sqlstate(exc) or "unknown"
    return None


def is_remote():
    """True when the master connection does not point at a local database."""
    if os.environ.get("DB_SECRET_NAME"):
        return True
    return os.environ.get("LOCAL_MASTER_HOST", "127.0.0.1") not in LOCAL_HOSTS


def existing_probe_objects():
    conn = db.master()
    try:
        names = [db.tenant_name(uid) for uid in PROBE_IDS]
        roles = conn.run(
            "SELECT rolname FROM pg_roles WHERE rolname = ANY(:n)", n=names
        )
        databases = conn.run(
            "SELECT datname FROM pg_database WHERE datname = ANY(:n)", n=names
        )
        return [r[0] for r in roles] + [d[0] for d in databases]
    finally:
        conn.close()


def cleanup():
    """Drop the probe tenants (safe to repeat); try every tenant before reporting a failure."""
    first_error = None
    for uid in PROBE_IDS:
        try:
            db.drop_playground(uid)
        except Exception as exc:
            first_error = first_error or exc
    if first_error:
        raise first_error


# Text planted in the definitions of tenant B's objects; tenant A must not find it anywhere.
MARKER = "probe_marker_b"


def run_probe():
    """Run every check and return a list of result dicts."""
    a, b, _ = PROBE_IDS
    name = {uid: db.tenant_name(uid) for uid in PROBE_IDS}
    leftovers = existing_probe_objects()
    if leftovers:
        raise RuntimeError(
            f"Probe objects already exist: {leftovers}. Run with --cleanup-only first."
        )

    results = []

    def record(cid, title, ok, detail=""):
        results.append({"id": cid, "title": title,
                        "status": "PASS" if ok else "FAIL", "detail": detail})

    def info(cid, title, detail):
        results.append({"id": cid, "title": title, "status": "INFO", "detail": detail})

    passwords = {uid: secrets.token_urlsafe(18) for uid in PROBE_IDS}
    conns = {}

    def open_as(uid, database=None):
        """Log in as the tenant, to its own database unless another one is named.

        Locally the tenant logs in where db.user_conn would (LOCAL_USER_HOST/PORT), not at the
        DB_HOST/DB_PORT defaults, which may be another PostgreSQL on the same machine.
        """
        where = {} if os.environ.get("DB_SECRET_NAME") else {
            "host": os.environ.get("LOCAL_USER_HOST", "127.0.0.1"),
            "port": int(os.environ.get("LOCAL_USER_PORT", "5432"))}
        return db.connect(user=name[uid], password=passwords[uid], database=database or name[uid], **where)

    def connect_state(uid, database):
        """None if the tenant could log in to ``database``, else the SQLSTATE it was refused with."""
        try:
            open_as(uid, database).close()
        except DatabaseError as exc:
            return sqlstate(exc) or "unknown"
        return None

    def master_value(sql, **params):
        master = db.master()
        try:
            return master.run(sql, **params)[0][0]
        finally:
            master.close()

    try:
        for uid in (a, b):
            db.create_playground(uid, passwords[uid])
        for uid in (a, b):
            conns[uid] = open_as(uid)

        # P01 own-database read/write
        own_ok = True
        for uid, marker in ((a, "A"), (b, "B")):
            conns[uid].run("CREATE TABLE probe_t (id integer, v text)")
            conns[uid].run("INSERT INTO probe_t VALUES (1, :v)", v=marker)
            own_ok = own_ok and conns[uid].run("SELECT v FROM probe_t") == [[marker]]
        record("P01", "Each tenant creates, writes and reads its own table", own_ok)

        # P02 a tenant cannot log in to another tenant's database, both directions
        states = {f"{me[-1]}->{other[-1]}": connect_state(me, name[other]) for me, other in ((a, b), (b, a))}
        record("P02", "Logging in to another tenant's database denied (A->B and B->A)",
               all(s == DENIED for s in states.values()), json.dumps(states))

        # P03 nor to the template or to any other database the master owns (setup closes them)
        home = master_value("SELECT current_database()")
        template_exists = bool(master_value("SELECT count(*) FROM pg_database WHERE datname = :d",
                                            d=db.TEMPLATE_DATABASE))
        master_conn = db.master()
        try:
            others = master_conn.run(
                "SELECT datname, pg_get_userbyid(datdba) = current_user FROM pg_database"
                " WHERE datallowconn AND datname NOT IN (:a, :b) ORDER BY datname", a=name[a], b=name[b])
        finally:
            master_conn.close()
        owned = [d for d, mine in others if mine and not db.TENANT_NAME_RE.fullmatch(d)]
        states = {d: connect_state(a, d) for d in owned}
        record("P03", "Logging in to the template and to the other databases the master owns denied",
               template_exists and home in states and all(s == DENIED for s in states.values()),
               f"template_exists={template_exists}, {json.dumps(states)} "
               "(run lambdas.provisioning.setup_databases first)")
        # P21 databases the master does not own and so cannot close (informational)
        foreign = {d: connect_state(a, d) for d, mine in others if not mine}
        info("P21", "Databases not owned by the master that a tenant could log in to with its password",
             json.dumps({d: "open" if s is None else s for d, s in foreign.items()})
             + " (the app never connects a tenant there; tenants do not hold their passwords)")

        # P04 nothing of tenant B is visible from tenant A: no names, no definitions
        conns[b].run(f"CREATE VIEW probe_v AS SELECT id, '{MARKER}'::text AS note FROM probe_t")
        conns[b].run(f"CREATE FUNCTION probe_f() RETURNS text LANGUAGE sql AS $$ SELECT '{MARKER}' $$")
        conns[b].run(f"CREATE TABLE probe_d (id integer, v text DEFAULT '{MARKER}' CHECK (v <> 'x{MARKER}'))")
        conns[b].run(f"COMMENT ON TABLE probe_t IS '{MARKER}'")
        conns[b].run(f"CREATE INDEX probe_i ON probe_d ((v || '{MARKER}'))")
        conns[b].run(f"CREATE TRIGGER probe_tr BEFORE INSERT ON probe_d FOR EACH ROW"
                     f" WHEN (NEW.v = '{MARKER}') EXECUTE FUNCTION suppress_redundant_updates_trigger()")
        # The same query run as B must find every marker, so a query that finds nothing for any
        # other reason cannot pass.
        footprint = (
            "SELECT (SELECT count(*) FROM pg_class WHERE relname IN ('probe_v', 'probe_d')),"
            " (SELECT count(*) FROM pg_proc WHERE prosrc LIKE :m),"
            " (SELECT count(*) FROM pg_views WHERE definition LIKE :m),"
            " (SELECT count(*) FROM pg_attrdef WHERE pg_get_expr(adbin, adrelid) LIKE :m),"
            " (SELECT count(*) FROM pg_constraint WHERE pg_get_constraintdef(oid) LIKE :m),"
            " (SELECT count(*) FROM pg_description WHERE description LIKE :m),"
            " (SELECT count(*) FROM pg_indexes WHERE indexdef LIKE :m),"
            " (SELECT count(*) FROM pg_trigger WHERE pg_get_triggerdef(oid) LIKE :m)")
        labels = ("tables", "functions", "views", "defaults", "checks", "comments", "indexes", "triggers")
        found = conns[a].run(footprint, m=f"%{MARKER}%")[0]
        control = conns[b].run(footprint, m=f"%{MARKER}%")[0]
        record("P04", "Another tenant's tables and definitions are not visible in the catalog",
               all(count == 0 for count in found) and all(count > 0 for count in control),
               json.dumps({"seen_by_other_tenant": dict(zip(labels, found)),
                           "seen_by_owner": dict(zip(labels, control))}))

        # P05 public schema
        state = attempt(conns[a], "CREATE TABLE public.probe_public (id integer)")
        record("P05", "CREATE TABLE in schema public denied", state == DENIED, f"sqlstate={state}")

        # P06 privilege escalation
        states = {
            "CREATE SCHEMA": attempt(conns[a], "CREATE SCHEMA probe_schema"),
            "CREATE ROLE": attempt(conns[a], "CREATE ROLE probe_role"),
            "CREATE DATABASE": attempt(conns[a], "CREATE DATABASE probe_db"),
            "ALTER other ROLE": attempt(conns[a], f"ALTER ROLE {name[b]} WITH PASSWORD 'x'"),
            "DROP other DATABASE": attempt(conns[a], f"DROP DATABASE {name[b]}"),
            "GRANT CONNECT on own DATABASE": attempt(conns[a], f"GRANT CONNECT ON DATABASE {name[a]} TO PUBLIC"),
        }
        # The grant is "allowed" with a warning when the role has no grant option; check the ACL too.
        public_connect = master_value("SELECT has_database_privilege('public', :d, 'CONNECT')", d=name[a])
        record("P06", "Schema/role/database creation, altering another tenant and opening its own database denied",
               all(s == DENIED for k, s in states.items() if k != "GRANT CONNECT on own DATABASE")
               and not public_connect,
               json.dumps({**states, "public_can_connect_after": public_connect}))

        # P07 RESET ROLE leaves the tenant a tenant
        conns[a].run("RESET ROLE")
        current = conns[a].run("SELECT current_user")[0][0]
        master_name = master_value("SELECT current_user")
        states = {"master": attempt(conns[a], f"SET ROLE {identifier(master_name)}"),
                  "other tenant": attempt(conns[a], f"SET ROLE {name[b]}")}
        record("P07", "RESET ROLE keeps the tenant role and SET ROLE to the master or another tenant is denied",
               current == name[a] and all(s == DENIED for s in states.values()),
               f"current_user={current}, SET ROLE sqlstates={json.dumps(states)}")

        # P08 role settings
        timeout = conns[a].run("SHOW statement_timeout")[0][0]
        path = conns[a].run("SHOW search_path")[0][0]
        database = conns[a].run("SELECT current_database()")[0][0]
        record("P08", "Role has statement_timeout=10s, the workspace search_path and its own database",
               timeout == "10s" and path == db.WORKSPACE_SCHEMA and database == name[a],
               f"statement_timeout={timeout}, search_path={path}, database={database}")

        # P09 statement_timeout is enforced (takes about 10 seconds)
        state = attempt(conns[a], "SELECT pg_sleep(12)")
        record("P09", "statement_timeout cancels a long query", state == "57014", f"sqlstate={state}")

        # P10 connection limit of 3
        extra = []
        try:
            extra = [open_as(a), open_as(a)]
            try:
                extra.append(open_as(a))
                state = None
            except DatabaseError as exc:
                state = sqlstate(exc)
        finally:
            for conn in extra:
                conn.close()
        record("P10", "Fourth concurrent connection for one role refused",
               state == "53300", f"sqlstate={state}")

        # P11 names that PostgreSQL keeps for the whole server (informational)
        row = conns[a].run(
            "SELECT (SELECT count(*) FROM pg_roles WHERE rolname = :n),"
            " (SELECT count(*) FROM pg_database WHERE datname = :n)", n=name[b])[0]
        info("P11", "Another tenant's role and database names are visible (server-wide catalogs)",
             f"pg_roles={row[0]}, pg_database={row[1]}")

        # P12 the production query path refuses several commands in one request
        try:
            db.run_single_statement(conns[a], "SET statement_timeout = 0; SELECT 1")
            state = None
        except DatabaseError as exc:
            state = sqlstate(exc)
        record("P12", "Several commands in one statement rejected (extended protocol)",
               state == "42601", f"sqlstate={state}")

        # P13 a tenant that rewrites its own role defaults still gets the limits in production sessions
        poisoned = attempt(conns[a], f"ALTER ROLE {name[a]} SET statement_timeout = 0")
        raw = open_as(a)
        try:
            raw_timeout = raw.run("SHOW statement_timeout")[0][0]
        finally:
            raw.close()
        guarded = open_as(a)
        try:
            db.apply_session_limits(guarded, a)
            guarded_timeout = guarded.run("SHOW statement_timeout")[0][0]
            guarded_path = guarded.run("SHOW search_path")[0][0]
        finally:
            guarded.close()
        record("P13", "apply_session_limits restores statement_timeout/search_path after a tenant alters its role",
               guarded_timeout == "10s" and guarded_path == db.WORKSPACE_SCHEMA,
               f"own ALTER ROLE sqlstate={poisoned}, plain session timeout={raw_timeout}, "
               f"guarded session timeout={guarded_timeout}, search_path={guarded_path}")

        def is_gone(uid):
            return master_value(
                "SELECT (SELECT count(*) FROM pg_database WHERE datname = :n)"
                " + (SELECT count(*) FROM pg_roles WHERE rolname = :n)", n=name[uid]) == 0

        def drop(uid):
            """Drop a tenant; return None if it worked, else the SQLSTATE it failed with."""
            try:
                db.drop_playground(uid)
            except Exception as exc:
                return sqlstate(exc) or type(exc).__name__
            return None

        def survivor_intact():
            return conns[b].run("SELECT v FROM probe_t") == [["B"]]

        def recreate(uid):
            """Re-create a tenant; False if a failed drop left it behind, which taints the case."""
            clean = is_gone(uid)
            db.create_playground(uid, passwords[uid])
            return clean

        # P14 teardown of a tenant that owns objects; the other tenant survives
        conns.pop(a).close()
        states = [drop(a), drop(a)]  # repeat must be harmless
        gone = is_gone(a)
        survivor = survivor_intact()
        record("P14", "Dropping a tenant that owns tables works, repeats safely, other tenant intact",
               states == [None, None] and gone and survivor,
               f"drop sqlstates={states}, dropped_cleanly={gone}, other_tenant_data_intact={survivor}")

        # P15 a tenant that owns a large object and default privileges is dropped with its database
        clean = recreate(a)
        conns[a] = open_as(a)
        conns[a].run("SELECT lo_from_bytea(0, 'probe'::bytea)")
        conns[a].run("ALTER DEFAULT PRIVILEGES GRANT SELECT ON TABLES TO PUBLIC")
        conns.pop(a).close()
        state = drop(a)
        gone = is_gone(a)
        record("P15", "Dropping a tenant that owns a large object and default privileges works",
               clean and state is None and gone,
               f"started_clean={clean}, drop sqlstate={state}, dropped_cleanly={gone}")

        # P16 privileges another tenant grants inside its own database do not block the drop
        clean = recreate(a)
        shared_blob = conns[b].run("SELECT lo_from_bytea(0, 'probe'::bytea)")[0][0]
        granted = {
            "table": attempt(conns[b], f"GRANT SELECT ON probe_t TO {name[a]} WITH GRANT OPTION"),
            "function": attempt(conns[b], f"GRANT EXECUTE ON FUNCTION probe_f() TO {name[a]}"),
            "large object": attempt(conns[b], f"GRANT SELECT ON LARGE OBJECT {shared_blob} TO {name[a]} WITH GRANT OPTION"),
            "default privileges": attempt(
                conns[b], f"ALTER DEFAULT PRIVILEGES GRANT SELECT ON TABLES TO {name[a]}"),
        }
        state = drop(a)
        gone = is_gone(a)
        survivor = survivor_intact()
        blob_kept = conns[b].run("SELECT count(*) FROM pg_largeobject_metadata WHERE oid = :o", o=shared_blob)[0][0] == 1
        borrowed = master_value(
            "SELECT count(*) FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.roleid"
            " JOIN pg_roles g ON g.oid = m.grantor"
            " WHERE r.rolname = :r AND g.rolname = current_user", r=name[b])
        record("P16", "Dropping a tenant that holds privileges granted by another tenant works",
               clean and not any(granted.values()) and state is None and gone and survivor
               and blob_kept and borrowed == 0,
               f"started_clean={clean}, failed grants={json.dumps({k: v for k, v in granted.items() if v})}, "
               f"drop sqlstate={state}, dropped_cleanly={gone}, other_tenant_data_intact={survivor}, "
               f"owner_object_kept={blob_kept}, admin_memberships_left_in_other_tenant={borrowed}")

        # P17 a tenant with an open session and a temporary table is dropped and its session ended
        clean = recreate(a)
        lingering = open_as(a)
        try:
            lingering.run("CREATE TEMP TABLE probe_tmp (id integer)")
            state = drop(a)
            gone = is_gone(a)
            try:
                lingering.run("SELECT 1")
                session_ended = False
            except Exception:
                session_ended = True
        finally:
            try:
                lingering.close()
            except Exception:
                pass
        record("P17", "Dropping a tenant with an open session and a temp table works and ends the session",
               clean and state is None and gone and session_ended,
               f"started_clean={clean}, drop sqlstate={state}, dropped_cleanly={gone}, session_ended={session_ended}")

        # P18 another tenant's large object cannot be read by its number
        clean = recreate(a)
        conns[a] = open_as(a)
        state = attempt(conns[a], "SELECT lo_get(:o)", o=shared_blob)
        record("P18", "Another tenant's large object cannot be reached by its OID",
               clean and state == "42704", f"started_clean={clean}, lo_get sqlstate={state}")

        # P19 tenant code that runs while a statement is planned cannot switch the time limit off.
        # Goes through the production query path with a 2 s budget instead of 10 s (about 4 s in all).
        conns[a].run("CREATE TABLE probe_w (id integer)")
        conns[a].run("CREATE FUNCTION probe_unlimit() RETURNS text LANGUAGE sql IMMUTABLE"
                     " AS $$ SELECT set_config('statement_timeout', '0', false) $$")
        states = {}
        for label, run in (
            ("read", lambda: db.run_read_query(
                conns[a], "SELECT probe_unlimit(), pg_sleep(6)", 10, db.statement_deadline(2))),
            ("write", lambda: db.run_statement(
                conns[a], "INSERT INTO probe_w SELECT length(probe_unlimit()) FROM pg_sleep(6)",
                db.statement_deadline(2))),
        ):
            try:
                run()
                states[label] = None
            except DatabaseError as exc:
                states[label] = sqlstate(exc)
            attempt(conns[a], "ROLLBACK")  # the read path leaves its transaction open after an error
        record("P19", "A function that resets statement_timeout during planning does not remove the time limit",
               all(state == "57014" for state in states.values()), f"sqlstates={json.dumps(states)}")

        # P20 reset gives a fresh database and keeps the role and its password
        conns.pop(a).close()
        db.reset_playground(a)
        conns[a] = open_as(a)  # the same password still works
        leftover = conns[a].run("SELECT to_regclass('workspace.probe_w') IS NOT NULL")[0][0]
        path = conns[a].run("SHOW search_path")[0][0]
        writable = attempt(conns[a], "CREATE TABLE probe_after_reset (id integer)") is None
        samples = conns[a].run(
            "SELECT count(*) FROM pg_namespace WHERE nspname IN ('sample_school', 'sample_shop', 'sample_company')")[0][0]
        public_connect = master_value("SELECT has_database_privilege('public', :d, 'CONNECT')", d=name[a])
        other_denied = connect_state(b, name[a]) == DENIED
        record("P20", "Reset empties the tenant database and keeps its role, password, workspace, "
               "samples and closed access",
               not leftover and path == db.WORKSPACE_SCHEMA and writable and survivor_intact()
               and (samples == 3 or not template_exists) and not public_connect and other_denied,
               f"old_table_left={leftover}, search_path={path}, workspace_writable={writable}, "
               f"shared_samples={samples}, public_can_connect={public_connect}, "
               f"other_tenant_denied={other_denied}")
    finally:
        for conn in conns.values():
            try:
                conn.close()
            except Exception:
                pass
        try:
            cleanup()
        except Exception as exc:
            # Keep the results readable; a tenant that cannot be dropped is itself a finding.
            record("CLEANUP", "Probe tenants removed after the run", False,
                   f"error={sqlstate(exc) or type(exc).__name__}; "
                   "run again with --cleanup-only after fixing the drop")
    return results


def to_markdown(results):
    lines = ["| ID | Check | Result | Detail |", "|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['id']} | {r['title']} | {r['status']} | {r['detail']} |")
    return "\n".join(lines)


def lambda_handler(event, context):
    """Direct-invoke entry point; requires an explicit confirmation payload."""
    if (event or {}).get("confirm") != CONFIRM:
        return {"statusCode": 400, "body": json.dumps({"error": f"confirm must be {CONFIRM}"})}
    if (event or {}).get("cleanup_only"):
        cleanup()
        return {"statusCode": 200, "body": json.dumps({"cleaned": list(PROBE_IDS)})}
    results = run_probe()
    failed = [r["id"] for r in results if r["status"] == "FAIL"]
    return {"statusCode": 200 if not failed else 500,
            "body": json.dumps({"failed": failed, "results": results})}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--run", action="store_true", help="confirm creating and dropping the probe tenants")
    parser.add_argument("--allow-remote", action="store_true", help="allow a non-local database")
    parser.add_argument("--cleanup-only", action="store_true", help="drop the probe tenants and exit")
    args = parser.parse_args(argv)
    if not args.run:
        parser.error("pass --run to create and drop the probe tenants")
    if is_remote() and not args.allow_remote:
        parser.error("database is not local; pass --allow-remote only if you own it")
    if args.cleanup_only:
        cleanup()
        print("probe tenants dropped")
        return 0
    results = run_probe()
    print(to_markdown(results))
    return 1 if any(r["status"] == "FAIL" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
