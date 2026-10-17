"""Run the API contract against production handlers and local PostgreSQL, with fake AWS."""

import contextlib
import io
import json
import os
import unittest

from tests.local_system import LocalSystem
from tests import run_live_e2e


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
