"""Opt-in acceptance runner against local production handlers/PostgreSQL, AWS simulated."""

import contextlib
import io
import json
import os
import unittest

from tests.local_system import LocalSystem
from tests.run_shared_acceptance import run


@unittest.skipUnless(os.environ.get('RUN_LOCAL_SHARED_ACCEPTANCE') == '1', 'local shared acceptance opt-in required')
class LocalSharedAcceptance(unittest.TestCase):
    def test_two_account_acceptance(self):
        system = LocalSystem()
        try:
            system.start()
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = run('http://127.0.0.1:4180',
                    {'A': ('student1@test.com', 'Demo#2026'), 'B': ('student2@test.com', 'Demo#2026')}, '0' * 40)
            print(output.getvalue())
            self.assertEqual(code, 0)
            checks = [json.loads(line) for line in output.getvalue().splitlines() if '"step"' in line]
            self.assertEqual(len(checks), 50)
            self.assertTrue(all(check['pass'] and check['request_id'].startswith('local-') for check in checks))
            self.assertNotIn('Demo#2026', output.getvalue())
        finally:
            system.close()
