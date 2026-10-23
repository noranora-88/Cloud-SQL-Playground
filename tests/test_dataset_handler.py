"""Offline tests for the dataset routes; no AWS credentials or database required."""

import json
import os
import unittest
from unittest.mock import MagicMock, patch

from botocore.exceptions import ClientError

from lambdas.dataset import catalog, handler

UID = "a11111111111"
SHOP = ["customers", "products", "orders", "order_items", "payments"]


def event(method, path, body=None):
    return {"rawPath": path, "body": json.dumps(body or {}), "requestContext": {
        "http": {"method": method}, "authorizer": {"lambda": {"user_id": UID}}}}


def post(path, body=None):
    return event("POST", path, body)


class DatasetRouteTests(unittest.TestCase):
    def test_reset_updates_the_configured_playground_table(self):
        with patch.dict(os.environ, {"PLAYGROUNDS_TABLE": "configured-playgrounds"}):
            response = handler.lambda_handler(post("/api/dataset/reset"), None)
        self.assertEqual(response["statusCode"], 200)
        handler.boto3.resource.return_value.Table.assert_called_once_with("configured-playgrounds")

    def setUp(self):
        self.events = []
        self.s3_missing, self.s3_wrong_header = set(), set()
        self.packaged = handler.read_packaged_csv  # the real reader, before it is patched
        self.master = MagicMock()
        self.master.run.side_effect = lambda sql, **kw: self.events.append(" ".join(sql.split()[:2]))
        self.user = MagicMock()
        for patcher in (
            patch.object(handler.db, "master", return_value=self.master),
            patch.object(handler.db, "user_conn", return_value=self.user),
            patch.object(handler.db, "reset_playground", side_effect=lambda uid: self.events.append(f"reset {uid}")),
            patch.object(handler, "import_dataset", side_effect=self.fake_import),
            patch.object(handler, "read_s3_csv", side_effect=self.from_s3),
            patch.object(handler, "read_packaged_csv", side_effect=self.from_package),
            patch.object(handler, "s3"),
            patch.object(handler.boto3, "resource"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def from_s3(self, dataset, table):
        self.events.append(f"s3 {dataset['dataset_id']}/{table}")
        if table in self.s3_missing:
            raise KeyError("NoSuchKey")
        return "wrong,header\n1,2\n" if table in self.s3_wrong_header else self.packaged(dataset, table)

    def from_package(self, dataset, table):
        self.events.append(f"package {dataset['dataset_id']}/{table}")
        return self.packaged(dataset, table)

    def fake_import(self, conn, dataset, csv_texts):
        self.events.append(f"import {dataset['dataset_id']}")
        self.imported = csv_texts
        return {table["name"]: table["rows"] for table in dataset["tables"]}

    def reads(self, source):
        return [entry for entry in self.events if entry.startswith(source)]

    def test_reset_with_an_unknown_dataset_is_refused_before_anything_is_dropped(self):
        for dataset_id in ("nope", "School ", ["school"], {"a": 1}, 5):
            with self.subTest(dataset_id=dataset_id):
                response = handler.lambda_handler(post("/api/dataset/reset", {"dataset_id": dataset_id}), None)
                self.assertEqual(response["statusCode"], 400)
                self.assertIn("school, shop, company", json.loads(response["body"])["error"])
        handler.db.master.assert_not_called()
        handler.db.user_conn.assert_not_called()

    def test_a_broken_manifest_on_a_post_answers_500_with_only_the_request_id(self):
        context = MagicMock(aws_request_id="req-10")
        broken = catalog.ManifestError("datasets/shop/dataset.json: bad table name")
        for path in ("/datasets/import", "/api/dataset/reset"):
            with self.subTest(path=path),                     patch.object(handler, "normalize_dataset_id", side_effect=broken),                     self.assertLogs(handler.logger, level="ERROR"):
                response = handler.lambda_handler(post(path, {"dataset_id": "shop"}), context)

                self.assertEqual(response["statusCode"], 500)
                self.assertEqual(json.loads(response["body"]),
                                 {"status": "error", "message": "Internal error (request ID req-10)"})
        handler.db.master.assert_not_called()
        handler.db.user_conn.assert_not_called()

    def test_import_with_an_unknown_dataset_is_refused(self):
        response = handler.lambda_handler(post("/datasets/import", {"dataset_id": "nope"}), None)

        self.assertEqual(response["statusCode"], 400)
        handler.db.user_conn.assert_not_called()

    def test_reset_reads_every_file_before_it_drops_the_schema(self):
        response = handler.lambda_handler(post("/api/dataset/reset", {"dataset_id": "shop"}), None)

        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(self.events[:7], [f"s3 shop/{table}" for table in SHOP] + [f"reset {UID}", "import shop"])
        self.assertEqual(len(self.reads("s3")), 5)  # not read a second time
        self.assertEqual(json.loads(response["body"])["tables_restored"], SHOP)

    def test_when_s3_has_the_whole_dataset_the_package_is_not_read(self):
        response = handler.lambda_handler(post("/datasets/import", {"dataset_id": "company"}), None)

        body = json.loads(response["body"])
        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(self.reads("package"), [])
        self.assertEqual(list(self.imported), ["departments", "employees", "payroll", "projects", "project_assignments"])
        self.assertEqual(body["rows_imported"]["payroll"], 1440)
        self.assertEqual(body["dataset_id"], "company")
        self.assertEqual(body["scope"], "personal (schema: workspace)")

    def test_one_table_missing_on_s3_means_every_table_comes_from_the_package(self):
        self.s3_missing = {"orders"}
        response = handler.lambda_handler(post("/datasets/import", {"dataset_id": "shop"}), None)

        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(self.reads("s3"), ["s3 shop/customers", "s3 shop/products", "s3 shop/orders"])  # then it stops asking
        self.assertEqual(self.reads("package"), [f"package shop/{table}" for table in SHOP])

    def test_a_file_on_s3_that_does_not_match_the_manifest_means_the_package_is_used(self):
        self.s3_wrong_header = {"products"}
        response = handler.lambda_handler(post("/datasets/import", {"dataset_id": "shop"}), None)

        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(self.reads("package"), [f"package shop/{table}" for table in SHOP])
        self.assertNotIn("wrong,header", "".join(self.imported.values()))

    def test_reset_keeps_the_schema_when_no_source_can_be_read(self):
        context = MagicMock(aws_request_id="req-7")
        self.s3_missing = {"instructors"}
        missing = FileNotFoundError("datasets/school/instructors.csv in bucket sqlpg-data-2026")
        with patch.object(handler, "read_packaged_csv", side_effect=missing):
            response = handler.lambda_handler(post("/api/dataset/reset"), context)

        self.assertEqual(response["statusCode"], 500)
        handler.db.reset_playground.assert_not_called()
        # The exception text names the bucket; the client only gets the request ID to quote.
        self.assertEqual(json.loads(response["body"]),
                         {"status": "error", "message": "Internal error (request ID req-7)"})

    def test_import_runs_on_the_users_connection_and_closes_it(self):
        handler.lambda_handler(post("/datasets/import", {"dataset_id": "school"}), None)

        handler.db.user_conn.assert_called_once_with(UID)
        self.user.run.assert_called_once_with("SET search_path TO workspace")
        self.user.close.assert_called_once()

    def test_a_failed_import_answers_500_without_the_database_text_and_closes_the_connection(self):
        context = MagicMock(aws_request_id="req-8")
        failure = RuntimeError('insert or update on table "enrollments" violates foreign key constraint')
        with patch.object(handler, "import_dataset", side_effect=failure):
            response = handler.lambda_handler(post("/datasets/import"), context)

        self.assertEqual(response["statusCode"], 500)
        self.assertEqual(json.loads(response["body"]),
                         {"status": "error", "message": "Internal error (request ID req-8)"})
        self.user.close.assert_called_once()

    def test_missing_dataset_id_and_aliases_still_mean_the_default_datasets(self):
        self.assertEqual(handler.normalize_dataset_id(None), "school")
        self.assertEqual(handler.normalize_dataset_id("academic_records"), "school")
        self.assertEqual(handler.normalize_dataset_id("ecommerce"), "shop")
        response = handler.lambda_handler(post("/datasets/import"), None)
        self.assertEqual(json.loads(response["body"])["dataset_id"], "school")

    def test_body_that_is_not_a_json_object_is_refused(self):
        request = post("/datasets/import")
        request["body"] = "[1, 2]"
        self.assertEqual(handler.lambda_handler(request, None)["statusCode"], 400)
        handler.db.user_conn.assert_not_called()

    def test_listing_comes_from_the_manifests_and_never_asks_s3(self):
        response = handler.lambda_handler(event("GET", "/datasets"), None)

        body = json.loads(response["body"])
        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(body["status"], "success")
        self.assertEqual([item["dataset_id"] for item in body["datasets"]], ["school", "shop", "company"])
        self.assertEqual(body["datasets"], json.loads(json.dumps(catalog.public_listing())))
        handler.s3.get_object.assert_not_called()
        self.assertEqual(self.events, [])

    def test_listing_answers_500_when_a_packaged_manifest_is_broken(self):
        context = MagicMock(aws_request_id="req-9")
        broken = catalog.ManifestError("datasets/shop/dataset.json: bad table name")
        with patch.object(handler.catalog, "public_listing", side_effect=broken):
            response = handler.lambda_handler(event("GET", "/datasets"), context)

        self.assertEqual(response["statusCode"], 500)
        self.assertEqual(json.loads(response["body"]),
                         {"status": "error", "message": "Internal error (request ID req-9)"})


def client_error(code):
    return ClientError({"Error": {"Code": code, "Message": "x"}}, "GetObject")


class LoadDatasetLoggingTests(unittest.TestCase):
    """Why the S3 copy was not used must reach the logs of a Lambda, which only emits WARNING."""

    def setUp(self):
        self.packaged = handler.read_packaged_csv
        self.failures = {}  # table -> exception or text to return instead of the real file

    def from_s3(self, dataset, table):
        outcome = self.failures.get(table)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome if outcome is not None else self.packaged(dataset, table)

    def load(self, dataset_id="shop"):
        with patch.object(handler, "read_s3_csv", side_effect=self.from_s3):
            return handler.load_dataset(dataset_id)

    def test_first_table_not_in_the_bucket_is_not_a_warning(self):
        for code in ("NoSuchKey", "404"):
            with self.subTest(code=code):
                self.failures = {"customers": client_error(code)}
                with self.assertNoLogs(handler.logger, level="WARNING"):
                    texts = self.load()
                self.assertEqual(list(texts), SHOP)

    def test_a_later_table_missing_is_one_warning_naming_the_table(self):
        self.failures = {"orders": client_error("NoSuchKey")}
        with self.assertLogs(handler.logger, level="WARNING") as logs:
            texts = self.load()
        self.assertEqual(len(logs.records), 1)
        self.assertEqual(logs.records[0].levelname, "WARNING")
        self.assertIn("shop", logs.output[0])
        self.assertIn("orders", logs.output[0])
        self.assertEqual(list(texts), SHOP)

    def test_a_header_mismatch_is_one_warning(self):
        self.failures = {"products": "wrong,header\n1,2\n"}
        with self.assertLogs(handler.logger, level="WARNING") as logs:
            self.load()
        self.assertEqual(len(logs.records), 1)
        self.assertIn("products", logs.output[0])

    def test_access_denied_on_the_first_table_is_one_warning(self):
        self.failures = {"customers": client_error("AccessDenied")}
        with self.assertLogs(handler.logger, level="WARNING") as logs:
            self.load()
        self.assertEqual(len(logs.records), 1)
        self.assertIn("customers", logs.output[0])
        self.assertIn("AccessDenied", logs.output[0])


class ReadS3CsvTests(unittest.TestCase):
    def test_reads_the_versioned_key_and_decodes_utf_8(self):
        body = MagicMock()
        body.read.return_value = "employee_id,first_name\n1,สมชาย\n".encode("utf-8")
        with patch.object(handler, "s3") as s3:
            s3.get_object.return_value = {"Body": body}
            text = handler.read_s3_csv(catalog.get_dataset("company"), "employees")

        s3.get_object.assert_called_once_with(
            Bucket=handler.BUCKET_NAME, Key="datasets/v2/company/employees.csv")
        self.assertEqual(text, "employee_id,first_name\n1,สมชาย\n")


if __name__ == "__main__":
    unittest.main()
