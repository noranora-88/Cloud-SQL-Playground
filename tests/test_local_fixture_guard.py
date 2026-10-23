"""Opt-in local regression: a dangling enum is not an empty schema for cleanup."""

import contextlib
import io
import os
import unittest

from tests.local_system import LocalSystem, UIDS
from tests.run_shared_acceptance import run as shared_run
from tests.run_runtime_acceptance import run as runtime_run
from tests.run_live_e2e import run as e2e_run
from tests.run_live_security import run_security_checks


@unittest.skipUnless(os.environ.get('RUN_LOCAL_FIXTURE_GUARD') == '1', 'disposable local fixture opt-in required')
class LocalFixtureGuard(unittest.TestCase):
    def exercise(self, runner):
        system = LocalSystem()
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                system.start()
                # A tenant database left behind with an enum in it: the runners must not take it
                # for an empty fixture and clean it up.
                system.db.create_playground(UIDS[0], "unused-fixture-password")
                connection = system.db.master(database=system.db.tenant_name(UIDS[0]))
                try:
                    connection.run("CREATE TYPE workspace.keep_enum AS ENUM ('safe')")
                finally:
                    connection.close()
                result = runner('http://127.0.0.1:4180',
                    {'A': ('student1@test.com', 'Demo#2026'), 'B': ('student2@test.com', 'Demo#2026')}, '0' * 40)
            self.assertIn(UIDS[0], system.playgrounds.items)  # Unconfirmed created session preserved.
            connection = system.db.master(database=system.db.tenant_name(UIDS[0]))
            try:
                self.assertEqual(connection.run(
                    'SELECT count(*) FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace '
                    'WHERE n.nspname=:schema AND t.typname=\'keep_enum\'', schema='workspace'), [[1]])
            finally:
                connection.close()
            return result
        finally:
            # This test explicitly owns the database/enum it created; cleanup is safe here.
            system.close()

    def test_shared_acceptance_preserves_dangling_enum(self):
        self.assertEqual(self.exercise(shared_run), 1)

    def test_runtime_acceptance_preserves_dangling_enum(self):
        rows = self.exercise(runtime_run)
        self.assertTrue(any(row['step'] == 'A: owner inspection required' for row in rows))
        self.assertFalse(any(row['step'].endswith('cleanup confirmed fixture') for row in rows))

    def test_legacy_e2e_preserves_dangling_enum(self):
        def runner(base, accounts, revision):
            return e2e_run(base, *accounts['A'])
        self.assertEqual(self.exercise(runner), 1)

    def test_legacy_security_preserves_dangling_enum(self):
        def runner(base, accounts, revision):
            return run_security_checks(base, accounts)
        rows = self.exercise(runner)
        self.assertEqual(next(row for row in rows if row['case'] == 'CLEANUP-01')['status'], 'BLOCKED')
