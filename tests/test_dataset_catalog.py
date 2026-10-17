"""Offline tests for the dataset manifest rules; no database or AWS needed."""

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lambdas.dataset import catalog


def manifest(dataset_id="demo", level="easy"):
    parents, children = f"{dataset_id}_parents", f"{dataset_id}_children"
    return {
        "dataset_id": dataset_id, "name": "ชุดทดลอง", "description": "สำหรับเทสต์", "level": level, "version": 2,
        "tables": [
            {"name": parents, "rows": 1,
             "columns": [{"name": "parent_id", "type": "INTEGER"}, {"name": "boss_id", "type": "INTEGER"}],
             "primary_key": ["parent_id"],
             "foreign_keys": [{"columns": ["boss_id"], "references": {"table": parents, "columns": ["parent_id"]}}]},
            {"name": children, "rows": 2,
             "columns": [{"name": "child_id", "type": "INTEGER"}, {"name": "parent_id", "type": "INTEGER"},
                         {"name": "amount", "type": "NUMERIC(10,2)"}],
             "primary_key": ["child_id"],
             "foreign_keys": [{"columns": ["parent_id"], "references": {"table": parents, "columns": ["parent_id"]}}]},
        ],
        "exercises": [{"id": f"{dataset_id}-01", "level": 1, "title": "ข้อแรก", "prompt": "แสดงทุกแถว",
                       "skills": ["WHERE"], "hint": "ใช้ SELECT", "solution": "SELECT 1;"}],
    }


def write(root, folder, data):
    path = Path(root) / folder
    path.mkdir()
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
    (path / "dataset.json").write_text(text, encoding="utf-8")


def child(m):
    return m["tables"][1]


def long_foreign_key_name(m):
    """Rename the child table to 41 characters and its foreign key column to 27: fk_ name is 72 long."""
    child(m)["name"] = "demo_" + "c" * 36
    child(m)["columns"][1]["name"] = "parent_reference_identifier"
    child(m)["foreign_keys"][0]["columns"] = ["parent_reference_identifier"]


BAD = {
    "dataset_id differs from the folder": lambda m: m.update(dataset_id="other"),
    "dataset level outside the list": lambda m: m.update(level="expert"),
    "version is not an integer": lambda m: m.update(version="2"),
    "empty name": lambda m: m.update(name=" "),
    "no tables": lambda m: m.update(tables=[]),
    "table name with upper case": lambda m: child(m).update(name="Children"),
    "table listed twice": lambda m: m["tables"].append(copy.deepcopy(child(m))),
    "rows is negative": lambda m: child(m).update(rows=-1),
    "column name with a space": lambda m: child(m)["columns"][0].update(name="child id"),
    "duplicate column": lambda m: child(m)["columns"].append({"name": "child_id", "type": "INTEGER"}),
    "type not allowed": lambda m: child(m)["columns"][0].update(type="SERIAL"),
    "type that carries SQL": lambda m: child(m)["columns"][0].update(type="TEXT); DROP TABLE x; --"),
    "primary key names a missing column": lambda m: child(m).update(primary_key=["nope"]),
    "empty primary key": lambda m: child(m).update(primary_key=[]),
    "foreign key column missing": lambda m: child(m)["foreign_keys"][0].update(columns=["nope"]),
    "foreign key to an unknown table": lambda m: child(m)["foreign_keys"][0]["references"].update(table="nowhere"),
    "foreign key table that is not a name": lambda m: child(m)["foreign_keys"][0]["references"].update(
        table=["demo_parents"]),
    "foreign key columns that are not a list of names": lambda m: child(m)["foreign_keys"][0].update(
        columns="parent_id"),
    "foreign key to a later table": lambda m: m["tables"][0]["foreign_keys"].append(
        {"columns": ["boss_id"], "references": {"table": "demo_children", "columns": ["child_id"]}}),
    "foreign key column counts differ": lambda m: child(m)["foreign_keys"][0].update(columns=["parent_id", "child_id"]),
    "two foreign keys on the same columns": lambda m: child(m)["foreign_keys"].append(
        copy.deepcopy(child(m)["foreign_keys"][0])),
    "foreign key name longer than 63 characters": long_foreign_key_name,
    "foreign key to a column that is not the primary key":
        lambda m: child(m)["foreign_keys"][0]["references"].update(columns=["boss_id"]),
    "exercises missing": lambda m: m.pop("exercises"),
    "exercise id used twice": lambda m: m["exercises"].append(copy.deepcopy(m["exercises"][0])),
    "exercise id without the dataset prefix": lambda m: m["exercises"][0].update(id="other-01"),
    "exercise level 4": lambda m: m["exercises"][0].update(level=4),
    "exercise without skills": lambda m: m["exercises"][0].update(skills=[]),
    "exercise skill outside the list": lambda m: m["exercises"][0].update(skills=["MAGIC"]),
    "exercise without solution": lambda m: m["exercises"][0].update(solution=" "),
    "exercise without hint": lambda m: m["exercises"][0].update(hint=""),
}


class ManifestRuleTests(unittest.TestCase):
    def test_a_valid_manifest_loads_with_its_thai_text(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, "demo", manifest())
            loaded = catalog.load_catalog(root)
        self.assertEqual(list(loaded), ["demo"])
        self.assertEqual(loaded["demo"]["name"], "ชุดทดลอง")

    def test_every_broken_manifest_is_refused_and_the_message_names_the_file(self):
        for label, mutate in BAD.items():
            with self.subTest(label), tempfile.TemporaryDirectory() as root:
                broken = manifest()
                mutate(broken)
                write(root, "demo", broken)
                with self.assertRaises(catalog.ManifestError) as caught:
                    catalog.load_catalog(root)
                self.assertIn("datasets/demo/dataset.json", str(caught.exception))

    def test_a_file_that_is_not_json_is_refused(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, "demo", "{not json")
            with self.assertRaises(catalog.ManifestError) as caught:
                catalog.load_catalog(root)
        self.assertIn("datasets/demo/dataset.json", str(caught.exception))

    def test_a_table_name_shared_by_two_datasets_is_refused(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, "demo", manifest())
            other = manifest("other")
            other["tables"][1]["name"] = "demo_children"
            write(root, "other", other)
            with self.assertRaises(catalog.ManifestError) as caught:
                catalog.load_catalog(root)
        self.assertIn("demo_children", str(caught.exception))

    def test_a_folder_without_a_manifest_is_ignored_and_an_empty_catalog_is_refused(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / "notes").mkdir()
            with self.assertRaises(catalog.ManifestError):
                catalog.load_catalog(root)
            write(root, "demo", manifest())
            self.assertEqual(list(catalog.load_catalog(root)), ["demo"])

    def test_datasets_are_listed_easiest_first(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, "alpha", manifest("alpha", "hard"))
            write(root, "zeta", manifest("zeta", "easy"))
            write(root, "mid", manifest("mid", "medium"))
            self.assertEqual(list(catalog.load_catalog(root)), ["zeta", "mid", "alpha"])

    def test_a_foreign_key_name_shared_by_two_datasets_is_refused(self):
        def one_table(dataset_id, table, column):
            m = manifest(dataset_id)
            m["tables"] = [{"name": table, "rows": 1,
                            "columns": [{"name": "id", "type": "INTEGER"}, {"name": column, "type": "INTEGER"}],
                            "primary_key": ["id"],
                            "foreign_keys": [{"columns": [column], "references": {"table": table, "columns": ["id"]}}]}]
            return m

        with tempfile.TemporaryDirectory() as root:
            write(root, "dsx", one_table("dsx", "a_b", "c"))  # fk_a_b_c
            write(root, "dsy", one_table("dsy", "a", "b_c"))  # fk_a_b_c as well
            with self.assertRaises(catalog.ManifestError) as caught:
                catalog.load_catalog(root)
        self.assertIn("fk_a_b_c", str(caught.exception))
        self.assertIn("dsx", str(caught.exception))
        self.assertIn("dsy", str(caught.exception))

    def test_the_foreign_key_name_has_one_format(self):
        self.assertEqual(catalog.foreign_key_name("orders", ["customer_id"]), "fk_orders_customer_id")
        self.assertEqual(catalog.foreign_key_name("t", ["a", "b"]), "fk_t_a_b")

    def test_public_listing_passes_only_the_seven_exercise_keys(self):
        extra = manifest()
        extra["exercises"][0]["notes"] = "internal"
        with tempfile.TemporaryDirectory() as root:
            write(root, "demo", extra)
            loaded = catalog.load_catalog(root)
        with patch.object(catalog, "_catalog", loaded):
            listed = catalog.public_listing()
        self.assertEqual(list(listed[0]["exercises"][0]),
                         ["id", "level", "title", "prompt", "skills", "hint", "solution"])

    def test_the_s3_key_carries_the_version(self):
        self.assertEqual(catalog.s3_key(manifest(), "demo_parents"), "datasets/v2/demo/demo_parents.csv")


if __name__ == "__main__":
    unittest.main()
