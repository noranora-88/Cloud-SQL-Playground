"""Offline tests for the isolation probe's guards (no database is contacted)."""

import json
import os
import unittest
from unittest.mock import patch

from lambdas.provisioning import isolation_probe as probe


class FakeDatabaseError(Exception):
    pass


class TestProbeGuards(unittest.TestCase):
    def test_probe_ids_are_valid_user_ids_and_distinct(self):
        self.assertEqual(len(set(probe.PROBE_IDS)), 3)
        for uid in probe.PROBE_IDS:
            probe.db.validate_user_id(uid)

    def test_is_remote_detection(self):
        with patch.dict(os.environ, {"DB_SECRET_NAME": "sqlpg/master-credentials"}, clear=True):
            self.assertTrue(probe.is_remote())
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(probe.is_remote())
        with patch.dict(os.environ, {"LOCAL_MASTER_HOST": "localhost"}, clear=True):
            self.assertFalse(probe.is_remote())
        with patch.dict(os.environ, {"LOCAL_MASTER_HOST": "db.example.internal"}, clear=True):
            self.assertTrue(probe.is_remote())

    def test_main_requires_run_flag(self):
        with self.assertRaises(SystemExit):
            probe.main([])

    def test_main_refuses_remote_without_flag_before_touching_the_database(self):
        with patch.dict(os.environ, {"DB_SECRET_NAME": "x"}, clear=True), \
                patch.object(probe, "run_probe") as run, patch.object(probe, "cleanup") as clean:
            with self.assertRaises(SystemExit):
                probe.main(["--run"])
            run.assert_not_called()
            clean.assert_not_called()

    def test_lambda_handler_needs_confirmation(self):
        with patch.object(probe, "run_probe") as run:
            for event in (None, {}, {"confirm": "yes"}):
                with self.subTest(event=event):
                    response = probe.lambda_handler(event, None)
                    self.assertEqual(response["statusCode"], 400)
            run.assert_not_called()

    def test_lambda_handler_reports_failures_as_500(self):
        results = [{"id": "P01", "title": "t", "status": "PASS", "detail": ""},
                   {"id": "P02", "title": "t", "status": "FAIL", "detail": ""}]
        with patch.object(probe, "run_probe", return_value=results):
            response = probe.lambda_handler({"confirm": probe.CONFIRM}, None)
        self.assertEqual(response["statusCode"], 500)
        self.assertEqual(json.loads(response["body"])["failed"], ["P02"])

    def test_probe_aborts_when_probe_objects_already_exist(self):
        with patch.object(probe, "existing_probe_objects", return_value=["r_0badc0de0001"]), \
                patch.object(probe.db, "create_playground") as create:
            with self.assertRaises(RuntimeError):
                probe.run_probe()
            create.assert_not_called()

    def test_sqlstate_and_markdown(self):
        self.assertEqual(probe.sqlstate(FakeDatabaseError({"C": "42501"})), "42501")
        self.assertIsNone(probe.sqlstate(FakeDatabaseError("plain")))
        table = probe.to_markdown([{"id": "P01", "title": "Own table", "status": "PASS", "detail": "ok"}])
        self.assertIn("| P01 | Own table | PASS | ok |", table)


if __name__ == "__main__":
    unittest.main()
