"""Statements that install the read-only shared sample schemas (sample_school, sample_shop, sample_company).

They are installed once, by the database owner, into the template database that every tenant
database is copied from (lambdas/provisioning/setup_databases.py). Each statement runs on its own
through db.run_single_statement, so no SQL file and no psql are needed, and the values in the
INSERT statements are never read as pg8000 placeholders.
"""

from pathlib import Path

from lambdas.dataset import catalog
from lambdas.dataset.importer import parse_table
from lambdas.dataset.shared_version import marker as version_marker

DATASET_IDS = ("school", "shop", "company")
INSERT_BATCH = 200


def literal(value):
    return "NULL" if value == "" else "'" + value.replace("'", "''") + "'"


def dataset_statements(dataset_id):
    """Return (schema, marker, statements) for one shared sample schema, in the order they must run.

    The manifest is validated by catalog, so its names and types are safe in SQL. The marker binds
    the installed schema to the packaged manifest and CSV contents (shared_version).
    """
    dataset = catalog.get_dataset(dataset_id)
    schema = f"sample_{dataset_id}"
    texts = {table["name"]: (Path(catalog.DATASETS_DIR) / dataset_id / f"{table['name']}.csv").read_text(encoding="utf-8")
             for table in dataset["tables"]}
    parsed = {table["name"]: parse_table(table, texts[table["name"]]) for table in dataset["tables"]}
    marker = version_marker(dataset, texts)
    statements = [f"CREATE SCHEMA {schema}", f"REVOKE ALL ON SCHEMA {schema} FROM PUBLIC"]
    for table in dataset["tables"]:
        name = f"{schema}.{table['name']}"
        columns = ", ".join(f"{column['name']} {column['type']}" for column in table["columns"])
        statements.append(f"CREATE TABLE {name} ({columns}, PRIMARY KEY ({', '.join(table['primary_key'])}))")
        rows = parsed[table["name"]]
        for start in range(0, len(rows), INSERT_BATCH):
            values = ",\n".join("(" + ", ".join(literal(value) for value in row) + ")"
                                for row in rows[start:start + INSERT_BATCH])
            statements.append(f"INSERT INTO {name} VALUES {values}")
    for table in dataset["tables"]:
        for foreign_key in table["foreign_keys"]:
            target = foreign_key["references"]
            statements.append(f"ALTER TABLE {schema}.{table['name']} ADD FOREIGN KEY ({', '.join(foreign_key['columns'])}) "
                              f"REFERENCES {schema}.{target['table']} ({', '.join(target['columns'])})")
    statements.extend([
        f"REVOKE ALL ON ALL TABLES IN SCHEMA {schema} FROM PUBLIC",
        f"GRANT USAGE ON SCHEMA {schema} TO PUBLIC",
        f"GRANT SELECT ON ALL TABLES IN SCHEMA {schema} TO PUBLIC",
        f"COMMENT ON SCHEMA {schema} IS '{marker}'",
    ])
    return schema, marker, statements
