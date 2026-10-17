"""Opt-in security acceptance on real local handlers/PostgreSQL, with simulated AWS.

This does not verify API Gateway mapping/cache windows, natural token expiry or RDS TLS.
Only the disposable LocalSystem fixture is used; no AWS URL or credentials are accepted.
"""

import contextlib
import io
import os
import unittest

from tests.local_system import LocalSystem
from tests.run_live_security import CASES, run_security_checks


@unittest.skipUnless(os.environ.get("RUN_LOCAL_SECURITY") == "1", "disposable local security opt-in required")
class LocalSecurityChecks(unittest.TestCase):
    def test_two_tenant_security_contract(self):
        system = LocalSystem()
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                system.start()
                from lambdas.shared import auth_utils
                expired, _ = auth_utils.issue_jwt(system.users.items["student1@test.com"], hours=-1)
                results = run_security_checks("http://127.0.0.1:4180",
                    {"A": ("student1@test.com", "Demo#2026"), "B": ("student2@test.com", "Demo#2026")},
                    expired_token=expired, include_timeout=True, public_schema_approved=True)
            self.assertEqual({row["case"] for row in results}, {case for case, _ in CASES})
            self.assertEqual([row for row in results if row["status"] != "PASS"], [])
            self.assertTrue(all(request_id.startswith("local-") for row in results for request_id in row["request_ids"]))
            print(f"LOCAL security: {len(results)} PASS; AWS simulated; expired token is a signed fixture")
        finally:
            system.close()
