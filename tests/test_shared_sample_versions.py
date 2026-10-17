"""Shared metadata must not advertise a different installed sample revision."""

import re
import unittest
from unittest.mock import patch

from database.build_shared_samples import build_sql
from lambdas.dataset import shared_samples


class SharedSampleVersions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.markers = dict(re.findall(r"COMMENT ON SCHEMA (\w+) IS '([^']+)';", build_sql()))

    def metadata(self, rows):
        with patch.object(shared_samples.db, "run_single_statement", return_value=rows):
            return shared_samples.metadata(object())

    def test_correct_installed_markers_show_all_shared_tables(self):
        tables, relationships = self.metadata(list(self.markers.items()))
        self.assertEqual(len(tables), 14)
        self.assertTrue(relationships)
        self.assertTrue(all(table["read_only"] for table in tables))

    def test_other_version_is_not_advertised(self):
        tables, relationships = self.metadata([("sample_school", "sqlpg-shared-v1:old")])
        self.assertEqual((tables, relationships), ([], []))

    def test_wrong_digest_with_same_version_is_not_advertised(self):
        marker = self.markers["sample_school"].split(":")[0] + ":wrong-data"
        tables, relationships = self.metadata([("sample_school", marker)])
        self.assertEqual((tables, relationships), ([], []))

    def test_missing_or_unmarked_schema_is_not_advertised(self):
        self.assertEqual(self.metadata([]), ([], []))
        self.assertEqual(self.metadata([("sample_school", None)]), ([], []))
