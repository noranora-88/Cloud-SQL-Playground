"""Check the sample datasets and every exercise solution against a real PostgreSQL 16.

The real dataset, schema and query handlers run against two throwaway playgrounds. AWS is not
contacted: the S3 read, the query history write and the DynamoDB update of a reset are stubbed.

Run from the repository root, with PostgreSQL 16 from docker-compose.yml running. The master
connection may be a non-superuser role with CREATEROLE and CREATEDB, as on RDS. The handlers read
these environment variables through lambdas.shared.db (defaults in brackets):

    LOCAL_MASTER_USER, LOCAL_MASTER_PASSWORD   required: the master role
    LOCAL_MASTER_HOST [127.0.0.1], LOCAL_MASTER_PORT [5432], LOCAL_MASTER_DATABASE [playground]
    LOCAL_USER_PASSWORD                        required: the password given to each playground role
    LOCAL_USER_HOST [127.0.0.1], LOCAL_USER_PORT [5432]   each playground role logs in to its own database
    DB_HOST [127.0.0.1], DB_PORT [5432], DB_NAME [playground]   other connections of the shared module

PowerShell (localdev is the password of docker-compose.yml):

    $env:LOCAL_MASTER_USER = "postgres"
    $env:LOCAL_MASTER_PASSWORD = "localdev"
    $env:LOCAL_USER_PASSWORD = "check-datasets-only"
    python -m database.check_datasets

bash:

    export LOCAL_MASTER_USER=postgres LOCAL_MASTER_PASSWORD=localdev LOCAL_USER_PASSWORD=check-datasets-only
    python -m database.check_datasets

Each playground is its own database, copied from the template database; build that first with
python -m lambdas.provisioning.setup_databases --run. It creates and drops the playgrounds
d5c0ffee0001 and d5c0ffee0002. Exit code 1: a check failed.
"""

import json
import os
import sys
import threading
import time
from unittest.mock import patch

os.environ.pop("DB_SECRET_NAME", None)  # local connections, never Secrets Manager

from lambdas.dataset import catalog, handler as dataset_handler  # noqa: E402
from lambdas.query import handler as query_handler  # noqa: E402
from lambdas.schema import handler as schema_handler  # noqa: E402
from lambdas.shared import db  # noqa: E402

USER, OTHER = "d5c0ffee0001", "d5c0ffee0002"
IMPORT_SECONDS = 5  # the Router Lambda has 15 s and RDS db.t3.micro is slower than a laptop
results = []
READER_SQL = "SELECT pg_sleep(4), (SELECT count(*) FROM students)"
COLUMNS_OF_ORDERS = ("SELECT count(*) FROM information_schema.columns "
                     "WHERE table_schema = current_schema() AND table_name = 'orders'")
VIEW_COUNT = ("SELECT count(*) FROM information_schema.views "
              "WHERE table_schema = current_schema() AND table_name = 'my_students'")


def check(name, passed, detail=""):
    results.append(bool(passed))
    print(f"{'PASS' if passed else 'FAIL'} | {name} | {detail}")


def call(handler, user_id, method, path, body=None):
    """Invoke a handler as API Gateway would; return (status, body, seconds)."""
    event = {"rawPath": path, "body": json.dumps(body or {}),
             "requestContext": {"http": {"method": method}, "authorizer": {"lambda": {"user_id": user_id}}}}
    started = time.monotonic()
    response = handler.lambda_handler(event, None)
    return response["statusCode"], json.loads(response["body"] or "{}"), time.monotonic() - started


def load(user_id, dataset_id):
    return call(dataset_handler, user_id, "POST", "/datasets/import", {"dataset_id": dataset_id})


def run(user_id, sql):
    return call(query_handler, user_id, "POST", "/api/query/execute", {"sql": sql})


def restore(user_id, dataset_id, what):
    """Re-import a dataset after a check changed it; a restore that fails is a FAIL line."""
    status, _, _ = load(user_id, dataset_id)
    check(f"restore {dataset_id} after {what}", status == 200, f"status={status}")


def scalar(user_id, sql):
    status, body, _ = run(user_id, sql)
    return body["rows"][0][0] if status == 200 and body.get("rows") else None


def metadata(user_id):
    """The user's own tables and keys, without the read-only shared samples every database has."""
    body = call(schema_handler, user_id, "GET", "/api/schema/metadata")[1]
    return {**body,
            "tables": [table for table in body.get("tables", []) if not table.get("read_only")],
            "relationships": [row for row in body.get("relationships", [])
                              if row.get("from_schema") == db.WORKSPACE_SCHEMA]}


def table_names(user_id):
    return sorted(table["name"] for table in metadata(user_id).get("tables", []))


def check_imports(datasets):
    for dataset_id, dataset in datasets.items():
        expected = {table["name"]: table["rows"] for table in dataset["tables"]}
        status, body, seconds = load(USER, dataset_id)
        check(f"{dataset_id}: import through the handler", status == 200 and body.get("rows_imported") == expected,
              f"status={status} {seconds:.2f}s")
        check(f"{dataset_id}: import within {IMPORT_SECONDS} s", seconds <= IMPORT_SECONDS, f"{seconds:.2f}s")
        status, body, _ = load(USER, dataset_id)
        check(f"{dataset_id}: a second import gives the same rows",
              status == 200 and body.get("rows_imported") == expected, f"status={status}")
    wanted = sorted(table["name"] for dataset in datasets.values() for table in dataset["tables"])
    found = table_names(USER)
    check("no table is missing or left over after all imports", found == wanted, f"{len(found)} tables")


def check_diagram(datasets):
    body = metadata(USER)
    drawn = sorted((r["from_table"], r["from_column"], r["to_table"], r["to_column"])
                   for r in body.get("relationships", []))
    wanted = sorted((table["name"], key["columns"][0], key["references"]["table"], key["references"]["columns"][0])
                    for dataset in datasets.values() for table in dataset["tables"] for key in table["foreign_keys"])
    check("the ER diagram gets each foreign key exactly once", drawn == wanted,
          f"{len(drawn)} drawn, {len(wanted)} in the manifests")
    keys = {(table["name"], column["name"]) for table in body.get("tables", [])
            for column in table["columns"] if column["is_primary_key"]}
    wanted_keys = {(table["name"], column) for dataset in datasets.values()
                   for table in dataset["tables"] for column in table["primary_key"]}
    check("the primary keys match the manifests", keys == wanted_keys, f"{len(keys)} key columns")


def check_exercises(datasets):
    count = 0
    for dataset_id, dataset in datasets.items():
        for exercise in dataset["exercises"]:
            count += 1
            status, body, seconds = run(USER, exercise["solution"])
            if body.get("rows_affected") is not None:
                touched = body["rows_affected"]
                restore(USER, dataset_id, f"exercise {exercise['id']}")  # data back for the next exercise
            else:
                touched = body.get("row_count", 0)
            check(f"{exercise['id']}: the solution runs and touches at least one row",
                  status == 200 and touched >= 1 and not body.get("truncated"),
                  f"status={status} rows={touched} {seconds:.2f}s {body.get('error', '')}")
    check("all 30 exercises were run", count == 30, f"{count}")


def check_failed_import_keeps_the_old_tables(datasets):
    run(USER, "UPDATE students SET name = 'MARKER' WHERE student_id = 1")
    real = dataset_handler.read_packaged_csv

    def broken(dataset, table):
        text = real(dataset, table)
        if table != "enrollments":
            return text
        lines = text.replace("\r\n", "\n").rstrip("\n").split("\n")
        fields = lines[-1].split(",")
        fields[1] = "9999"  # a student that does not exist: the foreign key cannot be added
        return "\n".join(lines[:-1] + [",".join(fields)]) + "\n"

    with patch.object(dataset_handler, "read_packaged_csv", side_effect=broken):
        status, body, _ = load(USER, "school")
    marker = scalar(USER, "SELECT name FROM students WHERE student_id = 1")
    rows = scalar(USER, "SELECT count(*) FROM enrollments")
    enrollments = next(t["rows"] for t in datasets["school"]["tables"] if t["name"] == "enrollments")
    check("an import that fails half-way answers 500 and keeps the old tables",
          status == 500 and marker == "MARKER" and rows == enrollments, f"status={status} marker={marker} enrollments={rows}")
    text = json.dumps(body)
    check("the 500 body carries no database text", "9999" not in text and "violates" not in text, text[:80])
    restore(USER, "school", "the half-way failure")


def check_leftovers_do_not_block_an_import():
    statuses = [run(USER, sql)[0] for sql in (
        "DROP TABLE IF EXISTS order_items, payments, orders CASCADE",
        "CREATE TABLE orders (order_id int, customer_id int, product_id int, qty int, order_date date)",
        "CREATE VIEW my_students AS SELECT name FROM students",
        "CREATE TABLE notes (student_id int REFERENCES students (student_id), note text)",
        "INSERT INTO notes VALUES (1, 'keep me')")]
    old_columns = scalar(USER, COLUMNS_OF_ORDERS)
    view_before = scalar(USER, VIEW_COUNT)
    check("the setup of the leftovers worked: five statements ok, orders has 5 columns, the view exists",
          statuses == [200] * 5 and old_columns == 5 and view_before == 1,
          f"statuses={statuses} orders columns={old_columns} view={view_before}")
    school, shop = load(USER, "school")[0], load(USER, "shop")[0]
    kept = scalar(USER, "SELECT note FROM notes")
    columns = scalar(USER, COLUMNS_OF_ORDERS)
    view_after = scalar(USER, VIEW_COUNT)
    check("an old-shape table, a view and the user's own table with a foreign key do not block an import",
          school == 200 and shop == 200 and kept == "keep me" and columns == 4 and view_after == 0,
          f"school={school} shop={shop} note={kept} orders columns={columns} view={view_after}")
    run(USER, "DROP TABLE notes")


def check_two_users_at_once(datasets):
    failures = []
    barrier = threading.Barrier(2)  # both imports start together, so the overlap is by construction
    payroll = next(t["rows"] for t in datasets["company"]["tables"] if t["name"] == "payroll")

    def worker(user_id):
        try:
            barrier.wait(timeout=10)
            status, body, _ = load(user_id, "company")
            if status != 200:
                failures.append((user_id, status, body))
        except Exception as error:  # a crash inside the thread must not pass silently
            failures.append((user_id, "exception", repr(error)))

    for _ in range(3):
        barrier.reset()
        threads = [threading.Thread(target=worker, args=(user_id,)) for user_id in (USER, OTHER)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    check("two users import the largest dataset at the same moment, three rounds", not failures, str(failures)[:120])
    check("the other user has their own rows", scalar(OTHER, "SELECT count(*) FROM payroll") == payroll)


def check_import_while_the_table_is_in_use():
    restore(USER, "school", "the earlier checks")
    read = []
    reader = threading.Thread(target=lambda: read.append(
        run(USER, READER_SQL)[0]))
    reader.start()
    time.sleep(1)
    status, _, seconds = load(USER, "school")
    reader.join()
    check("an import waits for the user's own 4 s query and then succeeds",
          read == [200] and status == 200 and 2 <= seconds < 10,
          f"reader={read} status={status} {seconds:.1f}s")

    run(USER, "UPDATE students SET name = 'MARKER' WHERE student_id = 1")
    holder = db.user_conn(USER)
    try:
        holder.run("BEGIN")
        holder.run("LOCK TABLE students IN ACCESS SHARE MODE")
        status, _, seconds = load(USER, "school")
    finally:
        holder.run("ROLLBACK")
        holder.close()
    marker = scalar(USER, "SELECT name FROM students WHERE student_id = 1")
    check("an import blocked longer than the statement limit fails cleanly inside 12.5 s",
          status == 500 and seconds < 12.5 and marker == "MARKER", f"status={status} {seconds:.1f}s marker={marker}")
    restore(USER, "school", "the lock check")


def check_reset(datasets):
    wanted = [table["name"] for table in datasets["shop"]["tables"]]
    status, body, _ = call(dataset_handler, USER, "POST", "/api/dataset/reset", {"dataset_id": "shop"})
    found = table_names(USER)
    check("a reset leaves only the tables of the chosen dataset",
          status == 200 and body.get("tables_restored") == wanted and found == sorted(wanted),
          f"status={status} tables={found}")


def main():
    datasets = catalog.load_catalog()
    for user_id in (USER, OTHER):
        db.drop_playground(user_id)
        db.create_playground(user_id, os.environ["LOCAL_USER_PASSWORD"])
    try:
        with patch.object(dataset_handler, "read_s3_csv", side_effect=OSError("S3 is not used by this check")), \
                patch.object(dataset_handler.boto3, "resource"), \
                patch.object(query_handler, "record_query_history"):
            check_imports(datasets)
            check_diagram(datasets)
            check_exercises(datasets)
            check_failed_import_keeps_the_old_tables(datasets)
            check_leftovers_do_not_block_an_import()
            check_two_users_at_once(datasets)
            check_import_while_the_table_is_in_use()
            check_reset(datasets)
    finally:
        for user_id in (USER, OTHER):
            db.drop_playground(user_id)
    print(f"{sum(results)} PASS, {len(results) - sum(results)} FAIL")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
