"""Owner-run setup of the tenant template database; run once per database server.

Every tenant database is copied from the template (``CREATE DATABASE stu_<uid> TEMPLATE
stu_template``). The template holds the read-only shared samples and an empty ``workspace``
schema, and no tenant may connect to it. The template is built under another name and renamed
only when it is complete, so a tenant database is never copied from a half-built template.

Setup also closes the other databases the master owns (its own database ``DB_NAME``, and for
example ``postgres``) to tenants: they only need their own database. A database the master does
not own cannot be closed by it and is listed under ``still_open``. Tenant databases are never
touched, so a tenant keeps the samples its database was copied with until its playground is reset.

Run it when no playground is being created: a create that copies the template while setup drops
or renames it fails (the template is in use, or is being rebuilt) and has to be retried.

Local (Docker PostgreSQL, see database/README.md):
    python -m lambdas.provisioning.setup_databases --run [--rebuild]

Remote database: run from inside the VPC as a Lambda direct invoke with handler
``lambdas.provisioning.setup_databases.lambda_handler`` and the payload
``{"confirm": "SETUP_DATABASES"}`` (add ``"rebuild": true`` to replace the template, for example
after the sample datasets change). The Lambda needs the Router's DB_HOST, DB_SECRET_NAME and
DB_NAME, and a timeout of at least 60 seconds. Nothing here deletes tenant data.
"""

import argparse
import json
import sys

from pg8000.native import identifier

from lambdas.dataset.shared_install import DATASET_IDS, dataset_statements
from lambdas.provisioning.isolation_probe import is_remote
from lambdas.shared import db

CONFIRM = "SETUP_DATABASES"
STAGING_DATABASE = db.TEMPLATE_STAGING_DATABASE
SAMPLE_STATE_SQL = (
    "SELECT nspowner = current_user::regrole, obj_description(oid, 'pg_namespace')"
    " FROM pg_namespace WHERE nspname = :schema"
)
# Databases that accept connections, whether the master owns them, and whether PUBLIC can connect.
OTHER_DATABASES_SQL = (
    "SELECT datname, pg_get_userbyid(datdba) = current_user, has_database_privilege('public', datname, 'CONNECT')"
    " FROM pg_database WHERE datallowconn ORDER BY datname"
)


def sample_states(conn):
    """{schema: "kept" | "missing" | "wrong"} for each shared sample in the connected database."""
    states = {}
    for dataset_id in DATASET_IDS:
        schema, marker, _ = dataset_statements(dataset_id)
        state = conn.run(SAMPLE_STATE_SQL, schema=schema)
        if not state:
            states[schema] = "missing"
        else:
            owned, current = state[0]
            states[schema] = "kept" if owned and current == marker else "wrong"
    return states


def build(conn):
    """Fill an empty database with the workspace schema and every shared sample; one transaction."""
    conn.run("BEGIN")
    try:
        db.close_schema_public(conn)
        conn.run(f"CREATE SCHEMA IF NOT EXISTS {db.WORKSPACE_SCHEMA}")
        for dataset_id in DATASET_IDS:
            for statement in dataset_statements(dataset_id)[2]:
                db.run_single_statement(conn, statement)
        conn.run("COMMIT")
    except Exception:
        conn.run("ROLLBACK")
        raise


def setup(rebuild=False):
    """Create (or with ``rebuild`` replace) the template database and return what was done."""
    template = db.TEMPLATE_DATABASE
    conn = db.master()
    try:
        exists = bool(conn.run(db.DATABASE_EXISTS_SQL, name=template))
        if not exists or rebuild:
            # A build that failed earlier may have left the staging copy behind.
            conn.run(f"DROP DATABASE IF EXISTS {STAGING_DATABASE} WITH (FORCE)")
            conn.run(f"CREATE DATABASE {STAGING_DATABASE} TEMPLATE template0")
            conn.run(f"REVOKE ALL ON DATABASE {STAGING_DATABASE} FROM PUBLIC")
    finally:
        conn.close()

    if exists and not rebuild:
        target = db.master(database=template)
        try:
            samples = sample_states(target)
        finally:
            target.close()  # a template that has a session open cannot be copied
        wrong = [schema for schema, state in samples.items() if state != "kept"]
        if wrong:
            raise RuntimeError(f"Template {template} has shared samples {wrong} that are missing or of "
                               "another version; run again with rebuild to replace the template")
    else:
        staging = db.master(database=STAGING_DATABASE)
        try:
            build(staging)
        finally:
            staging.close()
        samples = {f"sample_{dataset_id}": "installed" for dataset_id in DATASET_IDS}

    conn = db.master()
    try:
        if not exists or rebuild:
            if exists:
                conn.run(f"DROP DATABASE {template} WITH (FORCE)")
            conn.run(f"ALTER DATABASE {STAGING_DATABASE} RENAME TO {template}")
        conn.run(f"REVOKE ALL ON DATABASE {template} FROM PUBLIC")
        closed, still_open = [], []
        for name, owned, public_connect in conn.run(OTHER_DATABASES_SQL):
            if db.TENANT_NAME_RE.fullmatch(name) or name == template:
                continue  # tenant databases are closed by create_playground
            if owned:
                conn.run(f"REVOKE CONNECT, TEMPORARY ON DATABASE {identifier(name)} FROM PUBLIC")
                closed.append(name)
            elif public_connect:
                still_open.append(name)
    finally:
        conn.close()
    return {"template": template, "created": not exists, "rebuilt": exists and rebuild,
            "samples": samples, "closed_to_tenants": [template] + closed, "still_open": still_open}


def lambda_handler(event, context):
    """Direct-invoke entry point; requires an explicit confirmation payload."""
    event = event or {}
    if event.get("confirm") != CONFIRM:
        return {"statusCode": 400, "body": json.dumps({"error": f"confirm must be {CONFIRM}"})}
    return {"statusCode": 200, "body": json.dumps(setup(rebuild=bool(event.get("rebuild"))))}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--run", action="store_true", help="confirm creating the template database")
    parser.add_argument("--rebuild", action="store_true", help="drop and create the template again")
    parser.add_argument("--allow-remote", action="store_true", help="allow a non-local database")
    args = parser.parse_args(argv)
    if not args.run:
        parser.error("pass --run to create the template database")
    if is_remote() and not args.allow_remote:
        parser.error("database is not local; pass --allow-remote only if you own it")
    print(json.dumps(setup(rebuild=args.rebuild)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
