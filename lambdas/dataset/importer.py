"""Import CSV data into a user's PostgreSQL playground."""

import csv
import io
import re

from lambdas.dataset.catalog import foreign_key_name

NAME_RE = re.compile(r"[a-z_][a-z0-9_]{0,40}")


def infer_type(values):
    values = [value for value in values if value != ""]
    if values and all(re.fullmatch(r"-?\d+", value) for value in values):
        return "BIGINT"
    if values and all(re.fullmatch(r"-?\d+(\.\d+)?", value) for value in values):
        return "NUMERIC"
    if values and all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) for value in values):
        return "DATE"
    return "TEXT"


def import_csv(conn, table, text):
    """Replace a table using the connection returned by db.user_conn(uid)."""
    if not isinstance(table, str) or not NAME_RE.fullmatch(table):
        raise ValueError("bad table name")

    reader = csv.reader(io.StringIO(text.lstrip("\ufeff"), newline=""), strict=True)
    header = next(reader, None)
    if not header or len(set(header)) != len(header) or any(
        not NAME_RE.fullmatch(column) for column in header
    ):
        raise ValueError("bad CSV header")

    data = []
    for line, row in enumerate(reader, start=2):
        if len(row) != len(header):
            raise ValueError(f"CSV row {line} has {len(row)} fields; expected {len(header)}")
        data.append(row)

    types = [infer_type(row[i] for row in data) for i in range(len(header))]
    conn.run("BEGIN")
    try:
        conn.run(f"DROP TABLE IF EXISTS {table} CASCADE")
        columns = ", ".join(f"{name} {kind}" for name, kind in zip(header, types))
        conn.run(f"CREATE TABLE {table} ({columns})")
        for start in range(0, len(data), 200):
            params, parts = {}, []
            for i, row in enumerate(data[start:start + 200]):
                placeholders = []
                for j, value in enumerate(row):
                    key = f"p{i}_{j}"
                    params[key] = None if value == "" else value
                    placeholders.append(f"CAST(:{key} AS {types[j]})")
                parts.append("(" + ", ".join(placeholders) + ")")
            conn.run(f"INSERT INTO {table} VALUES " + ", ".join(parts), **params)
        conn.run("COMMIT")
    except Exception:
        conn.run("ROLLBACK")
        raise
    return len(data)


BATCH_ROWS = 200


def parse_table(table, text):
    """Return the data rows of a CSV after checking it against its table in a dataset manifest.

    The header must be the manifest's column names in the same order, every row must have that
    many fields, and the number of rows must be the manifest's ``rows``. Raises ValueError.
    A byte order mark and Windows line endings are accepted.
    """
    name = table["name"]
    expected = [column["name"] for column in table["columns"]]
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff"), newline=""), strict=True)
    try:
        header = next(reader, None)
        if header != expected:
            raise ValueError(f"{name}: CSV header {header} does not match the manifest {expected}")
        rows = []
        for line, row in enumerate(reader, start=2):
            if len(row) != len(expected):
                raise ValueError(f"{name}: CSV row {line} has {len(row)} fields; expected {len(expected)}")
            rows.append(row)
    except csv.Error as exc:
        raise ValueError(f"{name}: malformed CSV: {exc}") from exc
    if len(rows) != table["rows"]:
        raise ValueError(f"{name}: CSV has {len(rows)} rows; the manifest says {table['rows']}")
    return rows


def import_dataset(conn, dataset, csv_texts):
    """Replace every table of a dataset in one transaction; return {table: row count}.

    ``conn`` is the connection from db.user_conn(uid) with search_path set to the user's schema.
    ``dataset`` is a validated manifest (lambdas.dataset.catalog), so its names and types are
    safe to put into SQL. Tables are created in manifest order with the declared types, then all
    primary keys are added, then all foreign keys. Any error rolls the whole import back, so the
    user keeps the tables they had, and the error is raised to the caller.
    """
    tables = dataset["tables"]
    parsed = {table["name"]: parse_table(table, csv_texts[table["name"]]) for table in tables}

    conn.run("BEGIN")
    try:
        for table in reversed(tables):
            conn.run(f"DROP TABLE IF EXISTS {table['name']} CASCADE")
        for table in tables:
            name = table["name"]
            types = [column["type"] for column in table["columns"]]
            columns = ", ".join(f"{column['name']} {column['type']}" for column in table["columns"])
            conn.run(f"CREATE TABLE {name} ({columns})")
            data = parsed[name]
            for start in range(0, len(data), BATCH_ROWS):
                params, parts = {}, []
                for i, row in enumerate(data[start:start + BATCH_ROWS]):
                    placeholders = []
                    for j, value in enumerate(row):
                        key = f"p{i}_{j}"
                        params[key] = None if value == "" else value
                        placeholders.append(f"CAST(:{key} AS {types[j]})")
                    parts.append("(" + ", ".join(placeholders) + ")")
                conn.run(f"INSERT INTO {name} VALUES " + ", ".join(parts), **params)
        for table in tables:
            conn.run(f"ALTER TABLE {table['name']} ADD PRIMARY KEY ({', '.join(table['primary_key'])})")
        for table in tables:
            for foreign_key in table["foreign_keys"]:
                own = foreign_key["columns"]
                target = foreign_key["references"]
                # The name is unique in the schema; the ER diagram query joins on constraint names.
                conn.run(
                    f"ALTER TABLE {table['name']} ADD CONSTRAINT {foreign_key_name(table['name'], own)} "
                    f"FOREIGN KEY ({', '.join(own)}) REFERENCES {target['table']} ({', '.join(target['columns'])})")
        counts = {}
        for table in tables:
            rows = conn.run(f"SELECT COUNT(*) FROM {table['name']}")
            counts[table["name"]] = int(rows[0][0])
        conn.run("COMMIT")
    except Exception:
        conn.run("ROLLBACK")
        raise
    return counts