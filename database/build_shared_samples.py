"""Generate owner-run SQL for immutable shared samples; never connects to AWS.

Run: python -m database.build_shared_samples --output shared-samples.sql
The database owner applies that file with psql -v ON_ERROR_STOP=1 -f shared-samples.sql.
Existing matching schemas are left unchanged; mismatches abort, never drop user data.
"""

import argparse
from pathlib import Path

from lambdas.dataset import catalog
from lambdas.dataset.importer import parse_table
from lambdas.dataset.shared_version import marker as version_marker


def literal(value):
    return "NULL" if value == "" else "'" + value.replace("'", "''") + "'"


def build_sql():
    statements = ["BEGIN;", "SELECT pg_advisory_xact_lock(hashtext('sqlpg:shared-samples'));"]
    for dataset_id in ("school", "shop", "company"):
        dataset = catalog.get_dataset(dataset_id)
        schema = f"sample_{dataset_id}"
        texts = {table["name"]: (Path(catalog.DATASETS_DIR) / dataset_id / f"{table['name']}.csv").read_text(encoding="utf-8")
                 for table in dataset["tables"]}
        parsed = {table["name"]: parse_table(table, texts[table["name"]]) for table in dataset["tables"]}
        marker = version_marker(dataset, texts)
        statements.append(f"""DO $shared$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = '{schema}') THEN
    IF NOT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = '{schema}'
      AND nspowner = current_user::regrole
      AND obj_description(oid, 'pg_namespace') = '{marker}') THEN
      RAISE EXCEPTION 'Shared sample schema {schema} is not the expected owner/version';
    END IF;
    RETURN;
  END IF;
  CREATE SCHEMA {schema};
  REVOKE ALL ON SCHEMA {schema} FROM PUBLIC;""")
        for table in dataset["tables"]:
            name = f"{schema}.{table['name']}"
            columns = ", ".join(f"{column['name']} {column['type']}" for column in table["columns"])
            statements.append(f"CREATE TABLE {name} ({columns}, PRIMARY KEY ({', '.join(table['primary_key'])}));")
            for start in range(0, len(parsed[table["name"]]), 200):
                rows = parsed[table["name"]][start:start + 200]
                values = ",\n".join("(" + ", ".join(literal(value) for value in row) + ")" for row in rows)
                statements.append(f"INSERT INTO {name} VALUES {values};")
        for table in dataset["tables"]:
            for foreign_key in table["foreign_keys"]:
                target = foreign_key["references"]
                statements.append(f"ALTER TABLE {schema}.{table['name']} ADD FOREIGN KEY ({', '.join(foreign_key['columns'])}) "
                                  f"REFERENCES {schema}.{target['table']} ({', '.join(target['columns'])});")
        statements.extend([
            f"REVOKE ALL ON ALL TABLES IN SCHEMA {schema} FROM PUBLIC;",
            f"GRANT USAGE ON SCHEMA {schema} TO PUBLIC;",
            f"GRANT SELECT ON ALL TABLES IN SCHEMA {schema} TO PUBLIC;",
            f"COMMENT ON SCHEMA {schema} IS '{marker}';",
            "END $shared$;",
        ])
    statements.append("COMMIT;")
    return "\n".join(statements) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    Path(args.output).write_text(build_sql(), encoding="utf-8")
