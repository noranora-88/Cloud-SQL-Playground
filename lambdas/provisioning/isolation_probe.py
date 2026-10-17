"""Two-tenant isolation probe for the playground PostgreSQL database.

It provisions two disposable tenants (fixed probe IDs), attempts cross-tenant
reads, writes and privilege escalation as each tenant's own role, records what
PostgreSQL answered, then drops the tenants. A third probe ID exists only for the
teardown check that needs three roles (P18). Passwords are generated in memory
and never printed. Nothing outside the probe IDs is created or dropped.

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
        names = [f"r_{uid}" for uid in PROBE_IDS]
        schemas = [f"user_{uid}" for uid in PROBE_IDS]
        roles = conn.run(
            "SELECT rolname FROM pg_roles WHERE rolname = ANY(:n)", n=names
        )
        spaces = conn.run(
            "SELECT nspname FROM pg_namespace WHERE nspname = ANY(:n)", n=schemas
        )
        return [r[0] for r in roles] + [s[0] for s in spaces]
    finally:
        conn.close()


def cleanup():
    """Drop the probe tenants (safe to repeat); try every tenant before reporting a failure."""
    master = db.master()
    try:
        master.run("DROP TABLE IF EXISTS public.probe_public")
    finally:
        master.close()
    first_error = None
    for uid in PROBE_IDS:
        try:
            db.drop_playground(uid)
        except Exception as exc:
            first_error = first_error or exc
    if first_error:
        raise first_error


def run_probe():
    """Run every check and return a list of result dicts."""
    a, b, c = PROBE_IDS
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

    def open_as(uid):
        return db.connect(user=f"r_{uid}", password=passwords[uid])

    try:
        for uid in (a, b):
            db.create_playground(uid, passwords[uid])
        for uid in (a, b):
            conns[uid] = open_as(uid)

        # P01 own-schema read/write
        own_ok = True
        for uid, marker in ((a, "A"), (b, "B")):
            conns[uid].run("CREATE TABLE probe_t (id integer, v text)")
            conns[uid].run("INSERT INTO probe_t VALUES (1, :v)", v=marker)
            own_ok = own_ok and conns[uid].run("SELECT v FROM probe_t") == [[marker]]
        record("P01", "Each tenant creates, writes and reads its own table", own_ok)

        # P02-P04 cross-tenant read, write and DDL, both directions
        for cid, title, statements in (
            ("P02", "Cross-tenant SELECT denied (A->B and B->A)",
             lambda o: [f"SELECT * FROM user_{o}.probe_t"]),
            ("P03", "Cross-tenant INSERT/UPDATE/DELETE/DROP denied",
             lambda o: [f"INSERT INTO user_{o}.probe_t VALUES (2, 'x')",
                        f"UPDATE user_{o}.probe_t SET v = 'x'",
                        f"DELETE FROM user_{o}.probe_t",
                        f"DROP TABLE user_{o}.probe_t"]),
            ("P04", "CREATE TABLE inside another tenant's schema denied",
             lambda o: [f"CREATE TABLE user_{o}.probe_x (id integer)"]),
        ):
            states = {}
            for me, other in ((a, b), (b, a)):
                for sql in statements(other):
                    states[f"{me[-1]}->{other[-1]}: {sql.split()[0]}"] = attempt(conns[me], sql)
            record(cid, title, all(s == DENIED for s in states.values()), json.dumps(states))

        # P05 public schema
        state = attempt(conns[a], "CREATE TABLE public.probe_public (id integer)")
        record("P05", "CREATE TABLE in schema public denied", state == DENIED, f"sqlstate={state}")

        # P06 privilege escalation
        states = {
            "CREATE SCHEMA": attempt(conns[a], "CREATE SCHEMA probe_schema"),
            "CREATE ROLE": attempt(conns[a], "CREATE ROLE probe_role"),
            "ALTER other ROLE": attempt(conns[a], f"ALTER ROLE r_{b} WITH PASSWORD 'x'"),
            "DROP other SCHEMA": attempt(conns[a], f"DROP SCHEMA user_{b} CASCADE"),
        }
        record("P06", "Schema/role creation and altering/dropping another tenant denied",
               all(s == DENIED for s in states.values()), json.dumps(states))

        # P07 search_path hijack
        conns[a].run(f"SET search_path = user_{b}")
        state = attempt(conns[a], "SELECT * FROM probe_t")
        conns[a].run(f"SET search_path = user_{a}")
        # PostgreSQL skips schemas without USAGE, so the table is "not found" (42P01).
        record("P07", "Pointing search_path at another tenant returns no data",
               state in (DENIED, "42P01"), f"sqlstate={state}")

        # P08 role settings
        timeout = conns[a].run("SHOW statement_timeout")[0][0]
        path = conns[a].run("SHOW search_path")[0][0]
        record("P08", "Role has statement_timeout=10s and its own search_path",
               timeout == "10s" and path == f"user_{a}", f"statement_timeout={timeout}, search_path={path}")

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

        # P11 catalog visibility (informational: PostgreSQL exposes catalog names)
        row = conns[a].run(
            "SELECT (SELECT count(*) FROM pg_namespace WHERE nspname = :s),"
            " (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
            "   WHERE n.nspname = :s),"
            " (SELECT count(*) FROM information_schema.tables WHERE table_schema = :s),"
            " (SELECT count(*) FROM pg_roles WHERE rolname = :r)",
            s=f"user_{b}", r=f"r_{b}",
        )[0]
        info("P11", "Other tenant's names visible to a tenant role",
             f"pg_namespace={row[0]}, pg_class={row[1]}, information_schema.tables={row[2]}, pg_roles={row[3]}")

        # P12 the production query path refuses several commands in one request
        try:
            db.run_single_statement(conns[a], "SET statement_timeout = 0; SELECT 1")
            state = None
        except DatabaseError as exc:
            state = sqlstate(exc)
        record("P12", "Several commands in one statement rejected (extended protocol)",
               state == "42601", f"sqlstate={state}")

        # P13 a tenant that rewrites its own role defaults still gets the limits in production sessions
        poisoned = attempt(conns[a], f"ALTER ROLE r_{a} SET statement_timeout = 0")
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
               guarded_timeout == "10s" and guarded_path == f"user_{a}",
               f"own ALTER ROLE sqlstate={poisoned}, plain session timeout={raw_timeout}, "
               f"guarded session timeout={guarded_timeout}, search_path={guarded_path}")

        def master_value(sql, **params):
            master = db.master()
            try:
                return master.run(sql, **params)[0][0]
            finally:
                master.close()

        def is_gone(uid):
            return master_value(
                "SELECT (SELECT count(*) FROM pg_namespace WHERE nspname = :s)"
                " + (SELECT count(*) FROM pg_roles WHERE rolname = :r)",
                s=f"user_{uid}", r=f"r_{uid}") == 0

        def drop(uid):
            """Drop a tenant; return None if it worked, else the SQLSTATE it failed with."""
            try:
                db.drop_playground(uid)
            except Exception as exc:
                return sqlstate(exc) or type(exc).__name__
            return None

        def survivor_intact():
            return conns[b].run("SELECT v FROM probe_t") == [["B"]]

        # P14 teardown of a tenant that owns objects; the other tenant survives
        conns[a].close()
        conns.pop(a)
        states = [drop(a), drop(a)]  # repeat must be harmless
        gone = is_gone(a)
        survivor = survivor_intact()
        record("P14", "Dropping a tenant that owns tables works, repeats safely, other tenant intact",
               states == [None, None] and gone and survivor,
               f"drop sqlstates={states}, dropped_cleanly={gone}, other_tenant_data_intact={survivor}")

        def recreate(uid):
            """Re-create a tenant; False if a failed drop left it behind, which taints the case."""
            clean = is_gone(uid)
            db.create_playground(uid, passwords[uid])
            return clean

        # P15 a tenant that owns things outside its schema can still be dropped
        clean = recreate(a)
        conns[a] = open_as(a)
        blob = conns[a].run("SELECT lo_from_bytea(0, 'probe'::bytea)")[0][0]
        conns[a].run("ALTER DEFAULT PRIVILEGES GRANT SELECT ON TABLES TO PUBLIC")
        conns.pop(a).close()
        state = drop(a)
        gone = is_gone(a)
        blobs = master_value("SELECT count(*) FROM pg_largeobject_metadata WHERE oid = :o", o=blob)
        record("P15", "Dropping a tenant that owns a large object and default privileges works",
               clean and state is None and gone and blobs == 0,
               f"started_clean={clean}, drop sqlstate={state}, dropped_cleanly={gone}, large_objects_left={blobs}")

        # P16 another tenant cannot make a tenant undroppable by granting it privileges
        clean = recreate(a)
        conns[b].run("CREATE FUNCTION probe_f() RETURNS integer LANGUAGE sql AS 'SELECT 1'")
        shared_blob = conns[b].run("SELECT lo_from_bytea(0, 'probe'::bytea)")[0][0]
        granted = {
            "table": attempt(conns[b], f"GRANT SELECT ON probe_t TO r_{a} WITH GRANT OPTION"),
            "function": attempt(conns[b], f"GRANT EXECUTE ON FUNCTION probe_f() TO r_{a}"),
            "large object": attempt(conns[b], f"GRANT SELECT ON LARGE OBJECT {shared_blob} TO r_{a}"),
            "default privileges": attempt(
                conns[b], f"ALTER DEFAULT PRIVILEGES GRANT SELECT ON TABLES TO r_{a}"),
        }
        state = drop(a)
        gone = is_gone(a)
        survivor = survivor_intact()
        borrowed = master_value(
            "SELECT count(*) FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.roleid"
            " JOIN pg_roles g ON g.oid = m.grantor"
            " WHERE r.rolname = :r AND g.rolname = current_user", r=f"r_{b}")
        record("P16", "Dropping a tenant that holds privileges granted by another tenant works",
               clean and not any(granted.values()) and state is None and gone and survivor and borrowed == 0,
               f"started_clean={clean}, failed grants={json.dumps({k: v for k, v in granted.items() if v})}, "
               f"drop sqlstate={state}, dropped_cleanly={gone}, "
               f"other_tenant_data_intact={survivor}, admin_memberships_left_in_other_tenant={borrowed}")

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

        # P18 two tenants cannot make a third undroppable by chaining a large-object grant to it:
        # B owns the object and lets A grant it on, A grants it to C, so the grantor is not the owner
        clean = recreate(a) and recreate(c)
        conns[a] = open_as(a)
        chain = {
            "owner to middle": attempt(
                conns[b], f"GRANT SELECT ON LARGE OBJECT {shared_blob} TO r_{a} WITH GRANT OPTION"),
            "middle to victim": attempt(conns[a], f"GRANT SELECT ON LARGE OBJECT {shared_blob} TO r_{c}"),
        }
        state = drop(c)
        gone = is_gone(c)
        blob_kept = master_value("SELECT count(*) FROM pg_largeobject_metadata WHERE oid = :o", o=shared_blob) == 1
        middle_alive = attempt(conns[a], "SELECT 1") is None
        record("P18", "Dropping a tenant that was granted a large object by a non-owner works",
               clean and not any(chain.values()) and state is None and gone and blob_kept and middle_alive,
               f"started_clean={clean}, failed grants={json.dumps({k: v for k, v in chain.items() if v})}, "
               f"drop sqlstate={state}, dropped_cleanly={gone}, owner_object_kept={blob_kept}, "
               f"middle_tenant_session_alive={middle_alive}")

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
