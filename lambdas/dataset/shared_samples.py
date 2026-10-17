"""Metadata for owner-installed, read-only shared datasets; private copies remain writable."""

import logging

from lambdas.dataset import catalog
from lambdas.dataset.shared_version import packaged_marker
from lambdas.shared import db

logger = logging.getLogger(__name__)


def metadata(conn):
    tables, relationships = [], []
    # Only our marked shared schemas are public; never list another tenant's objects here.
    installed = dict(db.run_single_statement(conn,
        "SELECT nspname, obj_description(oid, 'pg_namespace') FROM pg_namespace "
        "WHERE nspname IN ('sample_school', 'sample_shop', 'sample_company') "
        "AND obj_description(oid, 'pg_namespace') LIKE 'sqlpg-shared-v%'"))
    for dataset_id in ("school", "shop", "company"):
        schema = f"sample_{dataset_id}"
        if schema not in installed:
            continue
        if installed[schema] != packaged_marker(dataset_id):
            logger.warning("Shared sample schema %s does not match the packaged revision; owner installation required", schema)
            continue
        for table in catalog.get_dataset(dataset_id)["tables"]:
            name = f"{schema}.{table['name']}"
            tables.append({"name": name, "schema": schema, "table_name": table["name"], "read_only": True,
                "columns": [{"name": col["name"], "type": col["type"], "nullable": col["name"] not in table["primary_key"],
                             "default": None, "is_primary_key": col["name"] in table["primary_key"]}
                            for col in table["columns"]]})
            for foreign_key in table["foreign_keys"]:
                target = foreign_key["references"]
                for own, other in zip(foreign_key["columns"], target["columns"]):
                    relationships.append({"from_table": name, "from_column": own,
                        "to_table": f"{schema}.{target['table']}", "to_column": other,
                        "from_schema": schema, "from_table_name": table["name"],
                        "to_schema": schema, "to_table_name": target["table"],
                        "constraint_name": catalog.foreign_key_name(name, foreign_key["columns"])})
    return tables, relationships
