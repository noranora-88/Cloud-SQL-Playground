"""Generate owner-run SQL for immutable shared samples; never connects to AWS.

Run: python -m database.build_shared_samples --output shared-samples.sql
The normal way to install the samples is python -m lambdas.provisioning.setup_databases --run,
which puts them into the tenant template database. This file is for an owner who prefers psql:
apply it inside that template database with psql -v ON_ERROR_STOP=1 -f shared-samples.sql.
Existing matching schemas are left unchanged; mismatches abort, never drop user data.
"""

import argparse
from pathlib import Path

from lambdas.dataset.shared_install import DATASET_IDS, dataset_statements


def build_sql():
    statements = ["BEGIN;", "SELECT pg_advisory_xact_lock(hashtext('sqlpg:shared-samples'));"]
    for dataset_id in DATASET_IDS:
        schema, marker, body = dataset_statements(dataset_id)
        statements.append(f"""DO $shared$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = '{schema}') THEN
    IF NOT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = '{schema}'
      AND nspowner = current_user::regrole
      AND obj_description(oid, 'pg_namespace') = '{marker}') THEN
      RAISE EXCEPTION 'Shared sample schema {schema} is not the expected owner/version';
    END IF;
    RETURN;
  END IF;""")
        statements.extend(f"{statement};" for statement in body)
        statements.append("END $shared$;")
    statements.append("COMMIT;")
    return "\n".join(statements) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    Path(args.output).write_text(build_sql(), encoding="utf-8")
