"""The committed sample data against its manifests; no database or AWS needed."""

import csv
import importlib.util
import io
import re
import unittest
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from lambdas.dataset import catalog

ROOT = Path(__file__).resolve().parents[1] / "datasets"
# Words PostgreSQL reserves; a table or column with one of these names needs double quotes.
RESERVED = set("""all analyse analyze and any array as asc asymmetric both case cast check collate column
constraint create current_date current_role current_time current_timestamp current_user default deferrable
desc distinct do else end except false fetch for foreign from grant group having in initially intersect into
lateral leading limit localtime localtimestamp not null offset on only or order placing primary references
returning select session_user some symmetric table then to trailing true union unique user using variadic
when where window with""".split())


def read(dataset_id, table):
    """Header and data rows of one committed CSV (read_text turns \\r\\n into \\n)."""
    rows = list(csv.reader(io.StringIO((ROOT / dataset_id / f"{table}.csv").read_text(encoding="utf-8"))))
    return rows[0], rows[1:]


def column(dataset_id, table, name):
    header, rows = read(dataset_id, table)
    return [row[header.index(name)] for row in rows]


def converts(value, kind):
    """True when a CSV value can be cast to the declared type; an empty value is NULL."""
    if value == "" or kind == "TEXT":
        return True
    if kind in ("INTEGER", "BIGINT"):
        return re.fullmatch(r"-?\d+", value) is not None
    if kind == "BOOLEAN":
        return value in ("true", "false")
    try:
        if kind == "DATE":
            return date.fromisoformat(value).isoformat() == value
        if kind == "TIMESTAMP":
            return datetime.strptime(value, "%Y-%m-%d %H:%M:%S") is not None
    except ValueError:
        return False
    precision, scale = map(int, re.fullmatch(r"NUMERIC\((\d+),(\d+)\)", kind).groups())
    return re.fullmatch(rf"-?\d{{1,{precision - scale}}}(\.\d{{1,{scale}}})?", value) is not None


def generator():
    spec = importlib.util.spec_from_file_location("dataset_generator", ROOT / "generate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PackagedCatalogTests(unittest.TestCase):
    def test_three_datasets_fourteen_tables_and_the_agreed_row_counts(self):
        datasets = catalog.load_catalog()
        self.assertEqual(list(datasets), ["school", "shop", "company"])
        totals = {name: sum(table["rows"] for table in dataset["tables"]) for name, dataset in datasets.items()}
        self.assertEqual(totals, {"school": 322, "shop": 1480, "company": 1883})
        self.assertEqual(sum(len(dataset["tables"]) for dataset in datasets.values()), 14)
        self.assertTrue(all(total <= 2000 for total in totals.values()))
        self.assertEqual({dataset["version"] for dataset in datasets.values()}, {2})
        self.assertIs(catalog.load_catalog(), datasets)  # read once per container

    def test_aliases_and_unknown_ids(self):
        for value, expected in ((None, "school"), ("", "school"), ("academic_records", "school"), ("students", "school"),
                                ("school", "school"), ("ecommerce", "shop"), ("store", "shop"), ("company", "company")):
            self.assertEqual(catalog.normalize_dataset_id(value), expected)
        for value in ("nope", "School ", "companies", ["school"], {"a": 1}, 5):
            with self.subTest(value=value):
                with self.assertRaises(catalog.UnknownDataset) as caught:
                    catalog.normalize_dataset_id(value)
                self.assertIn("school, shop, company", str(caught.exception))

    def test_the_public_listing_has_the_old_fields_and_the_three_new_ones(self):
        school = catalog.public_listing()[0]
        self.assertEqual(set(school), {"dataset_id", "name", "description", "tables", "level", "row_counts", "exercises"})
        self.assertEqual(school["tables"], ["instructors", "courses", "students", "enrollments"])
        self.assertEqual(school["row_counts"], {"instructors": 12, "courses": 20, "students": 50, "enrollments": 240})
        self.assertEqual(school["level"], "easy")

    def test_no_name_is_a_reserved_word(self):
        for dataset in catalog.load_catalog().values():
            for table in dataset["tables"]:
                for name in [table["name"]] + [c["name"] for c in table["columns"]]:
                    self.assertNotIn(name, RESERVED, f"{table['name']}: {name}")


class CsvMatchesManifestTests(unittest.TestCase):
    def test_header_row_count_types_and_keys(self):
        for dataset_id, dataset in catalog.load_catalog().items():
            keys = {}
            for table in dataset["tables"]:
                with self.subTest(table=table["name"]):
                    header, rows = read(dataset_id, table["name"])
                    names = [c["name"] for c in table["columns"]]
                    self.assertEqual(header, names)
                    self.assertEqual(len(rows), table["rows"])
                    for row in rows:
                        self.assertEqual(len(row), len(names))
                        for value, col in zip(row, table["columns"]):
                            self.assertTrue(converts(value, col["type"]), f"{col['name']}={value!r} as {col['type']}")
                    positions = [names.index(c) for c in table["primary_key"]]
                    primary = [tuple(row[i] for i in positions) for row in rows]
                    self.assertTrue(all(all(part != "" for part in key) for key in primary), "empty primary key")
                    self.assertEqual(len(set(primary)), len(primary), "duplicate primary key")
                    keys[table["name"]] = set(primary)
                    for foreign_key in table["foreign_keys"]:
                        own = [names.index(c) for c in foreign_key["columns"]]
                        wanted = {tuple(row[i] for i in own) for row in rows} - {("",) * len(own)}
                        missing = wanted - keys[foreign_key["references"]["table"]]
                        self.assertFalse(missing, f"{foreign_key['columns']} has values with no parent row")

    def test_the_generator_gives_exactly_the_committed_files(self):
        module = generator()
        files = module.build()
        self.assertEqual(files, module.build())  # the same on every run
        self.assertEqual(len(files), 14)
        for name, text in files.items():
            self.assertNotIn("\r", text, name)
            self.assertEqual((ROOT / name).read_text(encoding="utf-8"), text, name)


class IntendedCasesTests(unittest.TestCase):
    """The spec lists cases the data must contain so that the exercises have something to find."""

    def test_school(self):
        enrolled = set(column("school", "enrollments", "student_id"))
        self.assertEqual(len(set(column("school", "students", "student_id")) - enrolled), 3)
        taken = Counter(column("school", "enrollments", "course_code"))
        self.assertEqual(len(set(column("school", "courses", "course_code")) - set(taken)), 2)
        self.assertEqual(column("school", "courses", "instructor_id").count(""), 2)
        grades = column("school", "enrollments", "grade")
        self.assertGreater(grades.count(""), 0)
        self.assertLess(grades.count(""), len(grades))
        self.assertGreater(max(taken.values()), 15)
        self.assertIn("1", column("school", "students", "year"))

    def test_shop(self):
        buyers = set(column("shop", "orders", "customer_id"))
        self.assertEqual(len(set(column("shop", "customers", "customer_id")) - buyers), 5)
        sold = set(column("shop", "order_items", "product_id"))
        self.assertEqual(len(set(column("shop", "products", "product_id")) - sold), 3)
        self.assertEqual(Counter(column("shop", "orders", "status")),
                         {"completed": 270, "cancelled": 18, "pending": 12})
        orders = set(column("shop", "orders", "order_id"))
        self.assertEqual(orders, set(column("shop", "order_items", "order_id")))  # no order without items
        paid = column("shop", "payments", "order_id")
        self.assertEqual(len(set(paid)), len(paid))
        self.assertEqual(len(orders - set(paid)), 20)
        header, items = read("shop", "order_items")
        totals = Counter()
        for row in items:
            totals[row[1]] += int(row[3]) * float(row[4])
        header, payments = read("shop", "payments")
        for row in payments:
            self.assertEqual(f"{totals[row[1]]:.2f}", row[3])
        self.assertIn("Stationery", column("shop", "products", "category"))
        self.assertIn("Kitchen", column("shop", "products", "category"))
        signup = dict(zip(column("shop", "customers", "customer_id"), column("shop", "customers", "signup_date")))
        header, order_rows = read("shop", "orders")
        for row in order_rows:  # ISO dates compare as text
            self.assertGreaterEqual(row[2], signup[row[1]], f"order {row[0]} predates its customer's signup")
        header, customer_rows = read("shop", "customers")
        self.assertTrue(any(row[2] == "Bangkok" and row[3].startswith("2024") for row in customer_rows))

    def test_company(self):
        header, employees = read("company", "employees")
        manager = {row[0]: row[3] for row in employees}
        self.assertEqual(list(manager.values()).count(""), 1)

        def depth(employee_id):
            return 1 if manager[employee_id] == "" else 1 + depth(manager[employee_id])

        self.assertEqual(max(depth(employee_id) for employee_id in manager), 5)
        self.assertEqual(sum(row[6] != "" for row in employees), 10)
        self.assertEqual(set(Counter(column("company", "payroll", "employee_id")).values()), {12})
        self.assertEqual(len(set(column("company", "payroll", "pay_month"))), 12)
        self.assertEqual(column("company", "projects", "end_date").count(""), 4)
        self.assertGreaterEqual(max(Counter(column("company", "project_assignments", "employee_id")).values()), 4)
        self.assertTrue(any(int(hours) < 5 for hours in column("company", "project_assignments", "hours_per_week")))
        weekly = Counter()
        header, assignment_rows = read("company", "project_assignments")
        for row in assignment_rows:
            weekly[row[0]] += int(row[3])
        self.assertLessEqual(max(weekly.values()), 60)


if __name__ == "__main__":
    unittest.main()
