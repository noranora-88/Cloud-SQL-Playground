"""Offline tests for the owner-run template setup; no database is contacted."""

import json
import os
import unittest
from unittest.mock import MagicMock, patch

from lambdas.dataset.shared_install import DATASET_IDS, dataset_statements
from lambdas.provisioning import setup_databases as setup

TEMPLATE, STAGING = "stu_template", "stu_template_next"
MARKERS = {f"sample_{d}": dataset_statements(d)[1] for d in DATASET_IDS}


class FakeServer:
    def __init__(self, template_exists=False, samples=None, databases=None, fail=None):
        self.template_exists = template_exists
        self.samples = samples or {}  # schema -> (owned by the master, marker)
        # (name, owned by the master, PUBLIC can connect) for OTHER_DATABASES_SQL
        self.databases = databases if databases is not None else [
            ("playground", True, True), ("postgres", True, True), ("template1", False, True),
            ("stu_0badc0de0001", True, False), (TEMPLATE, True, False)]
        self.fail = fail or {}
        self.log = []

    def master(self, database=None):
        conn = MagicMock()

        def run(sql, **params):
            self.log.append((database, sql))
            for prefix, exc in self.fail.items():
                if sql.startswith(prefix):
                    raise exc
            if sql == setup.db.DATABASE_EXISTS_SQL:
                return [[1]] if self.template_exists and params["name"] == TEMPLATE else []
            if sql == setup.db.PUBLIC_CAN_CREATE_SQL:
                return [[False]]
            if sql == setup.SAMPLE_STATE_SQL:
                state = self.samples.get(params["schema"])
                return [list(state)] if state else []
            if sql == setup.OTHER_DATABASES_SQL:
                return [list(row) for row in self.databases]
            return []

        conn.run.side_effect = run
        return conn

    def run_setup(self, rebuild=False):
        def single(conn, sql):
            self.log.append(("single", sql))
            for prefix, exc in self.fail.items():
                if sql.startswith(prefix):
                    raise exc
        with patch.object(setup.db, "master", side_effect=self.master), \
                patch.object(setup.db, "run_single_statement", side_effect=single):
            return setup.setup(rebuild=rebuild)

    def statements(self, where):
        return [sql for database, sql in self.log if database == where]


class TestSetupDatabases(unittest.TestCase):
    def test_a_new_server_builds_the_template_under_another_name_then_renames_it(self):
        server = FakeServer()
        result = server.run_setup()

        home = server.statements(None)
        create = home.index(f"CREATE DATABASE {STAGING} TEMPLATE template0")
        rename = home.index(f"ALTER DATABASE {STAGING} RENAME TO {TEMPLATE}")
        self.assertLess(create, rename)
        inside = server.statements(STAGING)
        self.assertEqual((inside[0], inside[-1]), ("BEGIN", "COMMIT"))
        self.assertIn("CREATE SCHEMA IF NOT EXISTS workspace", inside)
        self.assertEqual(server.statements(TEMPLATE), [])  # never built in place
        installed = server.statements("single")
        self.assertEqual(installed[:len(dataset_statements("school")[2])], dataset_statements("school")[2])
        self.assertEqual(set(result["samples"].values()), {"installed"})

    def test_databases_the_master_owns_are_closed_and_others_are_reported(self):
        result = FakeServer().run_setup()
        self.assertEqual(result["closed_to_tenants"], [TEMPLATE, "playground", "postgres"])
        self.assertEqual(result["still_open"], ["template1"])
        home = FakeServer()
        home.run_setup()
        revokes = [sql for sql in home.statements(None) if sql.startswith("REVOKE CONNECT")]
        self.assertEqual(revokes, ['REVOKE CONNECT, TEMPORARY ON DATABASE "playground" FROM PUBLIC',
                                   'REVOKE CONNECT, TEMPORARY ON DATABASE "postgres" FROM PUBLIC'])

    def test_a_failed_build_leaves_the_old_template_and_no_half_built_one(self):
        server = FakeServer(fail={"INSERT INTO sample_shop": RuntimeError("disk full")})
        with self.assertRaises(RuntimeError):
            server.run_setup()
        self.assertEqual(server.statements(STAGING)[-1], "ROLLBACK")
        self.assertFalse([sql for sql in server.statements(None) if "RENAME" in sql])

    def test_a_complete_template_is_kept_and_nothing_is_dropped(self):
        server = FakeServer(template_exists=True, samples={s: (True, m) for s, m in MARKERS.items()})
        result = server.run_setup()

        self.assertEqual((result["created"], result["rebuilt"]), (False, False))
        self.assertEqual(set(result["samples"].values()), {"kept"})
        self.assertFalse([sql for _, sql in server.log if sql.startswith(("DROP", "CREATE DATABASE", "ALTER DATABASE"))])
        self.assertEqual(server.statements("single"), [])

    def test_a_sample_of_another_version_stops_without_changing_the_template(self):
        samples = {s: (True, m) for s, m in MARKERS.items()}
        samples["sample_school"] = (True, "sqlpg-shared-v0:old")
        server = FakeServer(template_exists=True, samples=samples)
        with self.assertRaisesRegex(RuntimeError, "sample_school"):
            server.run_setup()
        self.assertFalse([sql for _, sql in server.log if sql.startswith(("DROP", "ALTER DATABASE"))])

    def test_rebuild_swaps_in_a_complete_new_template(self):
        server = FakeServer(template_exists=True)
        result = server.run_setup(rebuild=True)
        home = server.statements(None)
        order = [home.index(sql) for sql in (
            f"DROP DATABASE IF EXISTS {STAGING} WITH (FORCE)",
            f"CREATE DATABASE {STAGING} TEMPLATE template0",
            f"DROP DATABASE {TEMPLATE} WITH (FORCE)",
            f"ALTER DATABASE {STAGING} RENAME TO {TEMPLATE}")]
        self.assertEqual(order, sorted(order))
        self.assertTrue(result["rebuilt"])

    def test_entry_points_need_confirmation(self):
        with patch.object(setup, "setup") as run:
            for event in (None, {}, {"confirm": "yes"}):
                self.assertEqual(setup.lambda_handler(event, None)["statusCode"], 400)
            with self.assertRaises(SystemExit):
                setup.main([])
            with patch.dict(os.environ, {"DB_SECRET_NAME": "x"}, clear=True), self.assertRaises(SystemExit):
                setup.main(["--run"])
            run.assert_not_called()
            run.return_value = {"template": TEMPLATE}
            response = setup.lambda_handler({"confirm": setup.CONFIRM, "rebuild": True}, None)
        run.assert_called_once_with(rebuild=True)
        self.assertEqual(json.loads(response["body"]), {"template": TEMPLATE})


if __name__ == "__main__":
    unittest.main()
