"""Run the API contract against production handlers and local PostgreSQL, with fake AWS."""

import contextlib
import io
import json
import os
import unittest

from tests import local_system
from tests.local_system import LocalSystem
from tests import run_live_e2e


class FixtureGuard(unittest.TestCase):
    """The ID guard must see the old design's names too, without a database."""

    @staticmethod
    def conn(**present):
        class Conn:
            def run(self, sql, **params):
                for key, hit in present.items():
                    if key in sql and hit(params):
                        return [[1]]
                return []
        return Conn()

    def test_free_ids_pass(self):
        self.assertFalse(local_system.fixture_id_in_use(self.conn(), "c0de00000001", "r_new"))

    def test_each_name_form_is_refused(self):
        uid = "c0de00000001"
        for label, present in (
                ("tenant role", {"pg_roles": lambda p: p["name"] == "r_new"}),
                ("legacy role", {"pg_roles": lambda p: p["legacy"] == f"r_{uid}"}),
                ("database", {"pg_database": lambda p: p["name"] == "r_new"}),
                ("legacy schema", {"pg_namespace": lambda p: p["schema"] == f"user_{uid}"})):
            with self.subTest(label):
                self.assertTrue(local_system.fixture_id_in_use(self.conn(**present), uid, "r_new"))


@unittest.skipUnless(os.environ.get("RUN_LOCAL_SYSTEM") == "1", "disposable local system opt-in required")
class LocalSystemChecks(unittest.TestCase):
    def test_full_api_contract(self):
        system = LocalSystem()
        try:
            system.start()
            output = io.StringIO()
            with contextlib.redirect_stdout(output), self.assertNoLogs("lambdas.dataset.handler", level="WARNING"):
                code = run_live_e2e.run("http://127.0.0.1:4180", "student1@test.com", "Demo#2026")
            print(output.getvalue())
            self.assertEqual(code, 0)
            results = [json.loads(line) for line in output.getvalue().splitlines() if line.startswith("{")]
            self.assertEqual(len(results), 27)
            self.assertTrue(all(result["pass"] for result in results))
            self.assertTrue(all(result["request_id"].startswith("local-") for result in results))
            from lambdas.shared import auth_utils
            expired, _ = auth_utils.issue_jwt(system.users.items["student1@test.com"], hours=-1)
            status, _, _ = run_live_e2e.request("http://127.0.0.1:4180", "GET", "/session", token=expired)
            self.assertEqual(status, 401)  # Real signature, real expiration check; no AWS gateway.
        finally:
            system.close()
