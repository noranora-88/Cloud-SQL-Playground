"""Safety checks for the live runner; these tests never contact AWS."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from tests import run_live_e2e


class LiveRunnerSafetyTests(unittest.TestCase):
    def test_existing_session_stops_before_any_mutation(self):
        token = "secret-token-for-test"
        for status in (200, 409):
            with self.subTest(status=status):
                responses = [
                    (200, {"status": "ok"}, "health-id"),
                    (401, {"error": "bad password"}, "wrong-id"),
                    (200, {"token": token, "user_id": "a11111111111"}, "login-id"),
                    (401, {"error": "unauthorized"}, "no-token-id"),
                    (401, {"error": "unauthorized"}, "upload-id"),
                    (status, {"error": "session unavailable"}, "existing-id"),
                ]
                output = io.StringIO()
                with patch.object(run_live_e2e, "request", side_effect=responses) as call, \
                        redirect_stdout(output), redirect_stderr(output):
                    self.assertEqual(run_live_e2e.run("https://example.com", "a@example.com", "pw"), 1)
                self.assertEqual(call.call_count, len(responses))
                self.assertNotIn("DELETE", [args.args[1] for args in call.call_args_list])
                self.assertNotIn(token, output.getvalue())
                self.assertIn("existing-id", output.getvalue())

    def test_expected_row_counts_come_from_the_listing(self):
        listing = {"datasets": [{"dataset_id": "shop", "row_counts": {"orders": 300}},
                                {"dataset_id": "school", "row_counts": {"students": 50, "enrollments": 240}}]}
        self.assertEqual(run_live_e2e.expected_counts(listing, "school"), {"students": 50, "enrollments": 240})

    def test_expected_row_counts_fall_back_for_an_api_without_row_counts(self):
        for listing in ({}, {"datasets": [{"dataset_id": "school", "tables": ["students", "enrollments"]}]},
                        {"datasets": [{"dataset_id": "school", "row_counts": {}}]}):
            self.assertEqual(run_live_e2e.expected_counts(listing, "school"), {"students": 50, "enrollments": 150})


SCHOOL_COUNTS = {"students": 50, "enrollments": 240}
COMPANY_COUNTS = {"departments": 8, "employees": 120}
UID = "a11111111111"
SQL = "SELECT * FROM students LIMIT 5"


class FakeApi:
    """Answers every call of a successful run; keeps the calls it received."""

    def __init__(self, listing_datasets, company_counts=None, school_reset_counts=None):
        self.listing_datasets = listing_datasets
        self.company_counts = company_counts or COMPANY_COUNTS
        self.school_reset_counts = school_reset_counts or SCHOOL_COUNTS
        self.calls = []

    def __call__(self, base_url, method, path, *, token=None, data=None, headers=None):
        self.calls.append((method, path, data))
        key = (method, path.split("?")[0])
        created = any(c[:2] == ("POST", "/session") for c in self.calls)
        deleted = any(c[0] == "DELETE" for c in self.calls)
        if key == ("GET", "/health"):
            return 200, {"status": "ok"}, "r"
        if key == ("POST", "/auth/login"):
            if data["password"].endswith("-wrong"):
                return 401, {}, "r"
            return 200, {"token": "t", "user_id": UID}, "r"
        if key == ("GET", "/session"):
            if token is None:
                return 401, {}, "r"
            if not created or deleted:
                return 404, {}, "r"
            return 200, {"status": "ACTIVE", "created_at": "c", "user_id": UID}, "r"
        if key == ("POST", "/upload-url"):
            if token is None:
                return 401, {}, "r"
            return 200, {"s3_key": f"uploads/{UID}/e2e-check.csv", "upload_url": "u"}, "r"
        if key == ("POST", "/session"):
            return 201, {"user_id": UID, "schema_name": f"user_{UID}", "created_at": "c"}, "r"
        if key == ("GET", "/datasets"):
            return 200, {"datasets": self.listing_datasets}, "r"
        if key in (("POST", "/datasets/import"), ("POST", "/api/dataset/reset")):
            if data["dataset_id"] == "company":
                return 200, {"rows_imported": self.company_counts}, "r"
            if data['dataset_id'] == 'shop':
                return 200, {'rows_imported': {'products': 20, 'orders': 40}}, 'r'
            if key[1] == "/api/dataset/reset":
                return 200, {"rows_imported": self.school_reset_counts}, "r"
            return 200, {"rows_imported": SCHOOL_COUNTS}, "r"
        if key == ("GET", "/api/schema/metadata"):
            return 200, {"tables": [{"name": "students"}, {"name": "enrollments"}]}, "r"
        if key == ("POST", "/api/query/execute"):
            if 'pg_shdepend' in data['sql']:
                return 200, {'rows': [[f'user_{UID}', f'r_{UID}', False, False, False, 0, 0, 0, 0]]}, 'r'
            if "DROP" in data["sql"]:
                return 403, {}, "r"
            if data.get("explain"):
                return 200, {"explain": "plan"}, "r"
            return 200, {"status": "success", "rows": [1, 2, 3, 4, 5]}, "r"
        if key == ("GET", "/api/query/history"):
            return 200, {"history": [{"sql": SQL}]}, "r"
        if key == ("POST", "/api/playground/share"):
            return 201, {"share_id": "s"}, "r"
        if key == ("GET", "/api/playground/share"):
            return 200, {"sql": SQL}, "r"
        if key == ("DELETE", "/session"):
            return 200, {"status": "DELETED",
                         "actions": ["schema_dropped", "secret_deleted", "dynamo_deleted"]}, "r"
        raise AssertionError(f"unexpected call {method} {path}")


def listing_with_company():
    return [{"dataset_id": "school", "row_counts": SCHOOL_COUNTS},
            {"dataset_id": "company", "row_counts": COMPANY_COUNTS}]


def run_with(api):
    output, errors = io.StringIO(), io.StringIO()
    with patch.object(run_live_e2e, "request", side_effect=api), \
            redirect_stdout(output), redirect_stderr(errors):
        code = run_live_e2e.run("https://example.com", "a@example.com", "pw")
    return code, output.getvalue(), errors.getvalue()


def step_names(out):
    return [json.loads(line)["step"] for line in out.splitlines() if line.startswith("{")]


class CompanyStepsTests(unittest.TestCase):
    def test_shop_import_and_reset_run_when_listed(self):
        api = FakeApi(listing_with_company() + [{'dataset_id': 'shop', 'row_counts': {'products': 20, 'orders': 40}}])
        code, out, _ = run_with(api)
        self.assertEqual(code, 0)
        self.assertEqual(step_names(out)[-7:], ['import company', 'reset company', 'import shop', 'reset shop',
                                              'reset school', 'delete session', 'session gone'])

    def test_non_table_footprint_stops_before_import_reset_or_delete(self):
        fake = FakeApi(listing_with_company())
        def with_old_enum(*args, **kwargs):
            if (kwargs.get('data') or {}).get('sql') == run_live_e2e.EMPTY_PRIVATE_SQL:
                fake.calls.append((args[1], args[2], kwargs['data']))
                return 200, {'rows': [[f'user_{UID}', f'r_{UID}', False, False, False, 0, 0, 2, 1]]}, 'old-enum'
            return fake(*args, **kwargs)
        code, out, errors = run_with(with_old_enum)
        self.assertEqual(code, 1)
        self.assertFalse(any(method == 'DELETE' or path in ('/datasets/import', '/api/dataset/reset')
                             for method, path, _ in fake.calls))
        self.assertIn('owner must inspect session', errors)
        self.assertNotIn('secret-token', out)

    def test_lost_creation_response_does_not_import_reset_or_delete(self):
        fake = FakeApi(listing_with_company())
        def disconnect(*args, **kwargs):
            if args[1:3] == ('POST', '/session'):
                fake.calls.append(('POST', '/session', None))
                raise run_live_e2e.CheckFailed('Synthetic disconnect')
            return fake(*args, **kwargs)
        code, _, errors = run_with(disconnect)
        self.assertEqual(code, 1)
        self.assertFalse(any(method == 'DELETE' or path in ('/datasets/import', '/api/dataset/reset')
                             for method, path, _ in fake.calls))
        self.assertIn('owner must inspect session', errors)

    def test_result_line_of_every_step_has_seconds(self):
        code, out, _ = run_with(FakeApi(listing_with_company()))
        self.assertEqual(code, 0)
        lines = [json.loads(line) for line in out.splitlines() if line.startswith("{")]
        self.assertTrue(lines)
        for line in lines:
            self.assertIsInstance(line["seconds"], float, line["step"])
            self.assertEqual(line["seconds"], round(line["seconds"], 2))

    def test_company_steps_run_before_reset_school_when_listed(self):
        api = FakeApi(listing_with_company())
        code, out, _ = run_with(api)
        self.assertEqual(code, 0)
        steps = step_names(out)
        self.assertEqual(steps[steps.index("import company"):],
                         ["import company", "reset company", "reset school",
                          "delete session", "session gone"])
        self.assertIn(("POST", "/datasets/import", {"dataset_id": "company"}), api.calls)
        self.assertIn(("POST", "/api/dataset/reset", {"dataset_id": "company"}), api.calls)

    def test_wrong_company_count_fails_the_run(self):
        api = FakeApi(listing_with_company(), company_counts={"departments": 8, "employees": 1})
        code, _, err = run_with(api)
        self.assertEqual(code, 1)
        self.assertIn("import company", err)

    def test_no_company_request_when_the_api_does_not_list_it(self):
        school = {"dataset_id": "school", "row_counts": SCHOOL_COUNTS}
        for listing in ([school],
                        [school, {"dataset_id": "company", "row_counts": {}}],
                        [school, {"dataset_id": "company"}]):
            api = FakeApi(listing)
            code, out, _ = run_with(api)
            self.assertEqual(code, 0)
            self.assertNotIn("company", json.dumps(api.calls))
            self.assertNotIn("company", " ".join(step_names(out)))

    def test_reset_school_compares_with_the_import_counts(self):
        api = FakeApi([{"dataset_id": "school", "row_counts": SCHOOL_COUNTS}],
                      school_reset_counts={"students": 50, "enrollments": 150})
        code, _, err = run_with(api)
        self.assertEqual(code, 1)
        self.assertIn("reset school", err)

    def test_listing_promise_helper(self):
        self.assertTrue(run_live_e2e.listing_promises_counts({"datasets": listing_with_company()}, "company"))
        self.assertFalse(run_live_e2e.listing_promises_counts({"datasets": [{"dataset_id": "company"}]}, "company"))
        self.assertFalse(run_live_e2e.listing_promises_counts({}, "company"))


if __name__ == "__main__":
    unittest.main()
