"""Opt-in permission checks on the disposable local PostgreSQL fixture, never AWS."""

import json
import os
import unittest
from unittest.mock import patch

from lambdas.dataset import catalog, handler as dataset, shared_samples
from lambdas.schema import handler as schema
from lambdas.query import handler as query
from lambdas.shared import db


@unittest.skipUnless(os.environ.get("RUN_SHARED_SAMPLES_LOCAL") == "1", "shared sample local opt-in required")
class SharedSamplesLocal(unittest.TestCase):
    UIDS = ("c0de5a000001", "c0de5a000002")

    def setUp(self):
        self.assertEqual(os.environ.get("LOCAL_MASTER_HOST"), "127.0.0.1")
        self.assertEqual(os.environ.get("LOCAL_MASTER_PORT"), "55432")
        self.assertNotIn("DB_SECRET_NAME", os.environ)
        conn = db.master()
        try:
            for uid in self.UIDS:
                rows = db.run_single_statement(conn, f"SELECT count(*) FROM pg_database WHERE datname = '{db.tenant_name(uid)}'")
                self.assertEqual(rows, [[0]], "refuse existing fixture")
        finally:
            conn.close()
        for uid in self.UIDS:
            db.create_playground(uid)
            self.addCleanup(db.drop_playground, uid)

    def request(self, uid, sql):
        with patch.object(query, "record_query_history"):
            response = query.lambda_handler({"requestContext": {"http": {"method": "POST"},
                "authorizer": {"lambda": {"user_id": uid}}}, "body": json.dumps({"sql": sql})}, None)
        return response["statusCode"], json.loads(response["body"])

    def test_shared_reads_and_write_denials_for_both_tenants(self):
        for uid in self.UIDS:
            for dataset_id in ("school", "shop", "company"):
                for table in catalog.get_dataset(dataset_id)["tables"]:
                    status, body = self.request(uid, f"SELECT count(*) FROM sample_{dataset_id}.{table['name']}")
                    self.assertEqual(status, 200)
                    self.assertEqual(body["rows"], [[table["rows"]]])
            for sql in ("DELETE FROM sample_school.students", "UPDATE sample_school.students SET year = 9",
                        "INSERT INTO sample_school.students (student_id) VALUES (999999)",
                        "TRUNCATE sample_school.students", "DROP TABLE sample_school.students",
                        "ALTER TABLE sample_school.students ADD COLUMN hacked text",
                        "DROP SCHEMA sample_school CASCADE", "CREATE TABLE sample_school.hacked (id int)"):
                status, body = self.request(uid, sql)
                self.assertEqual(status, 400, sql)
                self.assertEqual(body["code"], "42501", sql)
            self.assertEqual(self.request(uid, "SELECT count(*) FROM sample_school.students")[1]["rows"], [[50]])

    def test_private_import_reset_and_metadata_do_not_modify_shared_samples(self):
        uid = self.UIDS[0]
        dataset.import_dataset_tables(uid, "school", {t["name"]: dataset.read_packaged_csv(catalog.get_dataset("school"), t["name"])
                                                     for t in catalog.get_dataset("school")["tables"]})
        self.assertEqual(self.request(uid, "DELETE FROM enrollments")[0], 200)
        self.assertEqual(self.request(self.UIDS[1], "SELECT count(*) FROM sample_school.students")[1]["rows"], [[50]])
        db.reset_playground(uid)
        self.assertEqual(self.request(uid, "CREATE TABLE notes (id int)")[0], 200)
        response = schema.lambda_handler({"requestContext": {"http": {"method": "GET"},
            "authorizer": {"lambda": {"user_id": uid}}}}, None)
        body = json.loads(response["body"])
        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(len([t for t in body["tables"] if t.get("read_only")]), 14)
        self.assertIn("notes", [t["name"] for t in body["tables"]])
        self.assertFalse(any(self.UIDS[1] in t["name"] for t in body["tables"]))

    def test_wrong_installed_revision_is_hidden_under_real_tenant_permissions(self):
        tenant = db.tenant_name(self.UIDS[0])
        conn = db.master(database=tenant)
        try:
            db.run_single_statement(conn, "BEGIN")
            db.run_single_statement(conn, "COMMENT ON SCHEMA sample_school IS 'sqlpg-shared-v2:wrong-data'")
            # SET permission is temporary fixture setup and is rolled back with the marker.
            db.run_single_statement(conn, f"GRANT {tenant} TO CURRENT_USER WITH SET TRUE")
            db.run_single_statement(conn, f"SET LOCAL ROLE {tenant}")
            tables, relationships = shared_samples.metadata(conn)
            self.assertEqual(len(tables), 10)
            self.assertFalse(any(table["schema"] == "sample_school" for table in tables))
            self.assertFalse(any(row["from_schema"] == "sample_school" for row in relationships))
        finally:
            db.run_single_statement(conn, "ROLLBACK")
            conn.close()
