"""Opt-in PostgreSQL regression checks; only a disposable local database is allowed."""

import concurrent.futures
import json
import os
import threading
import time
import tracemalloc
import unittest
from unittest.mock import patch

from lambdas.shared import db
from lambdas.dataset import catalog, handler as dataset
from lambdas.query import handler as query
from lambdas.schema import handler as metadata


@unittest.skipUnless(os.environ.get("RUN_LOCAL_DB_REGRESSIONS") == "1", "local database opt-in required")
class LocalDatabaseRegressions(unittest.TestCase):
    UID = "c0dec0de0001"
    OTHER = "c0dec0de0002"

    def setUp(self):
        self.assertEqual(os.environ.get("LOCAL_MASTER_HOST"), "127.0.0.1")
        self.assertEqual(os.environ.get("LOCAL_MASTER_PORT"), "55432")
        self.assertEqual(os.environ.get("LOCAL_USER_HOST"), "127.0.0.1")
        self.assertEqual(os.environ.get("LOCAL_USER_PORT"), "55432")
        self.assertNotIn("DB_SECRET_NAME", os.environ)
        db.create_playground(self.UID)
        db.create_playground(self.OTHER)
        self.addCleanup(db.drop_playground, self.OTHER)
        self.addCleanup(db.drop_playground, self.UID)

    def execute(self, sql, uid=None):
        request = {"requestContext": {"http": {"method": "POST"},
                   "authorizer": {"lambda": {"user_id": uid or self.UID}}},
                   "body": json.dumps({"sql": sql})}
        with patch.object(query, "record_query_history"):
            response = query.lambda_handler(request, None)
        return response["statusCode"], json.loads(response["body"])

    def test_postgres_special_numbers_are_browser_readable_for_select_and_returning(self):
        columns = "'NaN'::float8, 'Infinity'::float8, '-Infinity'::float8, 'NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric, ARRAY['NaN'::float8, 'Infinity'::float8]"
        expected = ["NaN", "Infinity", "-Infinity", "NaN", "Infinity", "-Infinity", ["NaN", "Infinity"]]
        for sql in (f"SELECT {columns}", f"VALUES ({columns})"):
            with self.subTest(sql=sql):
                status, body = self.execute(sql)
                self.assertEqual(status, 200)
                self.assertEqual(body["rows"], [expected])
                self.assertFalse(body["truncated"])
        self.assertEqual(self.execute("CREATE TABLE special_numbers (v numeric)")[0], 200)
        status, body = self.execute("INSERT INTO special_numbers VALUES ('NaN'), ('Infinity'), ('-Infinity') RETURNING v")
        self.assertEqual(status, 200)
        self.assertEqual(body["rows"], [["NaN"], ["Infinity"], ["-Infinity"]])
        self.assertEqual(body["total_rows"], 3)

    def test_metadata_pairs_composite_keys_without_confusing_shared_constraint_names(self):
        conn = db.user_conn(self.UID)
        try:
            conn.run("CREATE TABLE parent (a int, b int, CONSTRAINT shared_name PRIMARY KEY (a, b))")
            conn.run("CREATE TABLE child (id int PRIMARY KEY, x int, y int, CONSTRAINT shared_name FOREIGN KEY (x, y) REFERENCES parent(a, b))")
        finally:
            conn.close()
        response = metadata.lambda_handler({"requestContext": {"http": {"method": "GET"},
            "authorizer": {"lambda": {"user_id": self.UID}}}}, None)
        self.assertEqual(response["statusCode"], 200)
        body = json.loads(response["body"])
        pairs = {(row["from_table"], row["from_column"], row["to_table"], row["to_column"])
                 for row in body["relationships"] if row["from_table"] == "child"}
        self.assertEqual(len(pairs), 2)
        self.assertEqual(pairs, {("child", "x", "parent", "a"), ("child", "y", "parent", "b")})
        self.assertTrue(all(row["from_schema"] == "workspace" and row["to_schema"] == "workspace"
                            for row in body["relationships"] if row["from_table"] == "child"))
        child = next(table for table in body["tables"] if table["name"] == "child")
        self.assertEqual([column["name"] for column in child["columns"] if column["is_primary_key"]], ["id"])

    def test_reset_large_schema_preserves_role_password_and_other_tenant(self):
        other = db.user_conn(self.OTHER)
        try:
            other.run("CREATE TABLE keep_me (id int)")
            other.run("INSERT INTO keep_me VALUES (17)")
        finally:
            other.close()
        conn = db.user_conn(self.UID)
        try:
            conn.run("CREATE TYPE mood AS ENUM ('ok')")
            conn.run('CREATE TABLE "odd; table" (id int, feeling mood)')
            conn.run('CREATE VIEW "odd view" AS SELECT * FROM "odd; table"')
            conn.run('CREATE FUNCTION "odd function"() RETURNS int LANGUAGE sql AS $$ SELECT 7 $$')
            for number in range(800):
                conn.run(f"CREATE TABLE extra_{number} (id int primary key, payload text)")
        finally:
            conn.close()

        packaged = lambda dataset_id: {
            table["name"]: dataset.read_packaged_csv(catalog.get_dataset(dataset_id), table["name"])
            for table in catalog.get_dataset(dataset_id)["tables"]
        }
        with patch.object(dataset, "load_dataset", side_effect=packaged), \
                patch.object(dataset.boto3, "resource"):
            schema, name, counts = dataset.reset_user_schema(self.UID, "school")
        self.assertEqual((schema, name), ("workspace", "school"))
        self.assertEqual(counts["students"], 50)
        conn = db.user_conn(self.UID)  # the original password still works
        try:
            self.assertEqual(conn.run("SELECT count(*) FROM students"), [[50]])
            self.assertEqual(conn.run("SELECT count(*) FROM pg_tables WHERE schemaname = current_schema() AND tablename LIKE 'extra_%'"), [[0]])
        finally:
            conn.close()
        other = db.user_conn(self.OTHER)
        try:
            self.assertEqual(other.run("SELECT * FROM keep_me"), [[17]])
        finally:
            other.close()

    def test_update_delete_and_writable_cte_returning_complete_all_writes(self):
        self.assertEqual(self.execute("CREATE TABLE changes (id int, value int)")[0], 200)
        self.assertEqual(self.execute("INSERT INTO changes SELECT n, 0 FROM generate_series(1, 1500) n")[0], 200)
        for sql, expected_value in (
            ("UPDATE changes SET value = value + 1 RETURNING *", 1),
            ("WITH changed AS (UPDATE changes SET value = value + 1 RETURNING *) SELECT * FROM changed", 2),
        ):
            with self.subTest(sql=sql):
                status, body = self.execute(sql)
                self.assertEqual(status, 200, body)
                self.assertEqual((body["row_count"], body["total_rows"], body["truncated"]), (1000, 1500, True))
                status, checked = self.execute(f"SELECT count(*) FROM changes WHERE value = {expected_value}")
                self.assertEqual((status, checked["rows"]), (200, [[1500]]))
        status, body = self.execute("DELETE FROM changes RETURNING *")
        self.assertEqual((status, body["row_count"], body["total_rows"], body["truncated"]), (200, 1000, 1500, True))
        self.assertEqual(self.execute("SELECT count(*) FROM changes")[1]["rows"], [[0]])

    def test_planning_function_cannot_disable_timeout_in_read_or_returning_write(self):
        self.assertEqual(self.execute("CREATE TABLE timeout_marker (id int)")[0], 200)
        self.assertEqual(self.execute("CREATE FUNCTION unlimit() RETURNS text LANGUAGE sql IMMUTABLE AS $$ SELECT set_config('statement_timeout', '0', false) $$")[0], 200)
        for sql in (
            "SELECT unlimit(), pg_sleep(12)",
            "INSERT INTO timeout_marker SELECT length(unlimit()) FROM pg_sleep(12) RETURNING *",
        ):
            with self.subTest(sql=sql):
                started = time.monotonic()
                with patch.object(db, "statement_deadline", side_effect=lambda: time.monotonic() + 2):
                    status, body = self.execute(sql)
                self.assertEqual((status, body.get("code")), (408, "57014"))
                self.assertLess(time.monotonic() - started, 4)
        self.assertEqual(self.execute("SELECT count(*) FROM timeout_marker")[1]["rows"], [[0]])

    def test_student_cannot_drop_public_schema(self):
        status, body = self.execute("DROP SCHEMA public CASCADE")
        self.assertEqual((status, body.get("code")), (400, "42501"))
        conn = db.master(database=db.tenant_name(self.UID))
        try:
            self.assertEqual(conn.run("SELECT count(*) FROM pg_namespace WHERE nspname = 'public'"), [[1]])
        finally:
            conn.close()

    def test_a_tenant_of_the_old_design_is_dropped_with_its_schema_and_role(self):
        # Before 2026-10-22: schema user_<uid> and role r_<uid> in the master's database.
        uid = "c0dec0de0003"
        self.addCleanup(db.drop_playground, uid)  # a failure part way leaves nothing for the next run
        conn = db.master()
        try:
            conn.run(f"CREATE ROLE r_{uid} LOGIN PASSWORD 'old_design_only'")
            conn.run(f"GRANT r_{uid} TO CURRENT_USER")
            conn.run(f"CREATE SCHEMA user_{uid}")
            conn.run(f"GRANT USAGE, CREATE ON SCHEMA user_{uid} TO r_{uid}")
            conn.run(f"SET ROLE r_{uid}")
            conn.run(f"CREATE TABLE user_{uid}.students (id int)")
            conn.run("RESET ROLE")
        finally:
            conn.close()
        db.drop_playground(uid)
        conn = db.master()
        try:
            self.assertEqual(conn.run("SELECT count(*) FROM pg_roles WHERE rolname = :r", r=f"r_{uid}"), [[0]])
            self.assertEqual(conn.run("SELECT count(*) FROM pg_namespace WHERE nspname = :s", s=f"user_{uid}"), [[0]])
        finally:
            conn.close()

    def test_an_old_design_tenant_too_big_for_one_transaction_is_still_dropped(self):
        # More objects than the shared lock table holds: DROP SCHEMA ... CASCADE alone fails with
        # SQLSTATE 53200, so drop_playground must remove them in batches first.
        uid = "c0dec0de0004"
        self.addCleanup(db.drop_playground, uid)  # a failure part way leaves nothing for the next run
        conn = db.master()
        try:
            conn.run(f"CREATE ROLE r_{uid} LOGIN PASSWORD 'old_design_only'")
            conn.run(f"GRANT r_{uid} TO CURRENT_USER")
            conn.run(f"CREATE SCHEMA user_{uid}")
            conn.run(f"GRANT USAGE, CREATE ON SCHEMA user_{uid} TO r_{uid}")
            conn.run(f"SET ROLE r_{uid}")
            for start in range(0, 3000, 200):  # each batch commits, so creating them fits
                conn.run(f"DO $$ BEGIN FOR i IN {start}..{start + 199} LOOP"
                         f" EXECUTE format('CREATE TABLE user_{uid}.t%s (id text PRIMARY KEY)', i);"
                         " END LOOP; END $$")
            conn.run("RESET ROLE")
            # Positive control: the plain drop really runs out of locks on this server.
            with self.assertRaises(db.pg8000.exceptions.DatabaseError) as raised:
                conn.run(f"DROP SCHEMA user_{uid} CASCADE")
            self.assertEqual(raised.exception.args[0].get("C"), "53200")
        finally:
            conn.close()
        db.drop_playground(uid)
        conn = db.master()
        try:
            self.assertEqual(conn.run("SELECT count(*) FROM pg_roles WHERE rolname = :r", r=f"r_{uid}"), [[0]])
            self.assertEqual(conn.run("SELECT count(*) FROM pg_namespace WHERE nspname = :s", s=f"user_{uid}"), [[0]])
        finally:
            conn.close()

    def test_two_tenants_can_reset_at_the_same_time(self):
        barrier = threading.Barrier(2)

        def reset(uid):
            barrier.wait(timeout=5)
            db.reset_playground(uid)
            conn = db.user_conn(uid)
            try:
                conn.run("CREATE TABLE after_reset (id int)")
                conn.run("INSERT INTO after_reset VALUES (1)")
                return conn.run("SELECT count(*) FROM after_reset")
            finally:
                conn.close()

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(reset, (self.UID, self.OTHER)))
        self.assertEqual(results, [[[1]], [[1]]])

    def test_returning_is_bounded_while_every_insert_is_committed(self):
        conn = db.user_conn(self.UID)
        try:
            conn.run("CREATE TABLE returning_rows (id int primary key, payload text)")
        finally:
            conn.close()
        request = {"requestContext": {"http": {"method": "POST"},
                   "authorizer": {"lambda": {"user_id": self.UID}}},
                   "body": json.dumps({"sql": "INSERT INTO returning_rows SELECT n, repeat('x', 10000) FROM generate_series(1, 5000) n RETURNING *"})}
        tracemalloc.start()
        try:
            with patch.object(query, "record_query_history"):
                response = query.lambda_handler(request, None)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 20 * 1024 * 1024, f"RETURNING buffered {peak} bytes")
        self.assertEqual(response["statusCode"], 200, response["body"])
        result = json.loads(response["body"])
        self.assertTrue(result["truncated"])
        self.assertEqual(result["total_rows"], 5000)
        self.assertLessEqual(len(json.dumps(result["rows"])), query.MAX_RESULT_BYTES)
        self.assertLessEqual(len(result["rows"]), query.MAX_ROWS)
        conn = db.user_conn(self.UID)
        try:
            self.assertEqual(conn.run("SELECT count(*) FROM returning_rows"), [[5000]])
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
