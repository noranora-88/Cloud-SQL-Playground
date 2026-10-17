"""Offline rules for the practice exercises; database/check_datasets.py runs the solutions for real."""

import json
import re
import unittest

from lambdas.dataset import catalog
from lambdas.query.handler import DISALLOWED_PATTERN, statement_keyword


class ExerciseTests(unittest.TestCase):
    def setUp(self):
        self.datasets = catalog.load_catalog()
        self.tables = {dataset_id: {table["name"] for table in dataset["tables"]}
                       for dataset_id, dataset in self.datasets.items()}

    def each(self):
        for dataset_id, dataset in self.datasets.items():
            for exercise in dataset["exercises"]:
                yield dataset_id, exercise

    def test_ten_exercises_per_dataset_numbered_in_order(self):
        for dataset_id, dataset in self.datasets.items():
            self.assertEqual([exercise["id"] for exercise in dataset["exercises"]],
                             [f"{dataset_id}-{number:02d}" for number in range(1, 11)])

    def test_each_dataset_goes_from_level_1_to_level_3(self):
        for dataset_id, dataset in self.datasets.items():
            levels = [exercise["level"] for exercise in dataset["exercises"]]
            self.assertEqual(levels, sorted(levels), dataset_id)
            self.assertEqual(set(levels), {1, 2, 3}, dataset_id)

    def test_every_solution_is_one_statement_the_playground_accepts(self):
        for _, exercise in self.each():
            with self.subTest(exercise["id"]):
                sql = exercise["solution"]
                self.assertNotIn(";", sql.rstrip().rstrip(";"))
                self.assertIsNone(DISALLOWED_PATTERN.search(sql))
                self.assertIn(statement_keyword(sql), ("SELECT", "WITH", "UPDATE", "DELETE"))

    def test_a_solution_uses_tables_of_its_own_dataset_only(self):
        for dataset_id, exercise in self.each():
            with self.subTest(exercise["id"]):
                words = set(re.findall(r"[a-z_]+", exercise["solution"].lower()))
                foreign = set().union(*(names for other, names in self.tables.items() if other != dataset_id))
                self.assertTrue(words & self.tables[dataset_id])
                self.assertFalse(words & foreign)

    def test_an_exercise_that_changes_data_says_how_to_get_the_data_back(self):
        changing = [exercise for _, exercise in self.each()
                    if statement_keyword(exercise["solution"]) in ("UPDATE", "DELETE")]
        self.assertEqual({statement_keyword(exercise["solution"]) for exercise in changing}, {"UPDATE", "DELETE"})
        for exercise in changing:
            self.assertIn("นำเข้า", exercise["prompt"], exercise["id"])

    def test_the_listing_carries_every_exercise_and_stays_small(self):
        listing = catalog.public_listing()
        self.assertEqual(sum(len(item["exercises"]) for item in listing), 30)
        self.assertEqual(set(listing[0]["exercises"][0]), {"id", "level", "title", "prompt", "skills", "hint", "solution"})
        self.assertLess(len(json.dumps({"status": "success", "datasets": listing})), 60_000)


if __name__ == "__main__":
    unittest.main()
