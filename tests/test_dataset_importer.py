"""Offline tests for importing a whole dataset in one transaction; no database needed."""

import unittest

from lambdas.dataset.importer import import_dataset, parse_table

PARENTS = {"name": "parents", "rows": 2,
           "columns": [{"name": "parent_id", "type": "INTEGER"}, {"name": "boss_id", "type": "INTEGER"},
                       {"name": "joined_at", "type": "TIMESTAMP"}],
           "primary_key": ["parent_id"],
           "foreign_keys": [{"columns": ["boss_id"], "references": {"table": "parents", "columns": ["parent_id"]}}]}
LINKS = {"name": "links", "rows": 2,
         "columns": [{"name": "parent_id", "type": "INTEGER"}, {"name": "tag", "type": "TEXT"},
                     {"name": "amount", "type": "NUMERIC(10,2)"}, {"name": "active", "type": "BOOLEAN"}],
         "primary_key": ["parent_id", "tag"],
         "foreign_keys": [{"columns": ["parent_id"], "references": {"table": "parents", "columns": ["parent_id"]}}]}
DATASET = {"dataset_id": "demo", "tables": [PARENTS, LINKS]}
TEXTS = {"parents": "parent_id,boss_id,joined_at\n1,,2026-01-02 03:04:05\n2,1,2026-01-03 00:00:00\n",
         "links": "parent_id,tag,amount,active\n1,O'Neil,10.50,true\n2,b,,false\n"}


class FakeConnection:
    def __init__(self, fail_on=None):
        self.commands, self.fail_on = [], fail_on

    def run(self, sql, **params):
        self.commands.append((sql, params))
        if self.fail_on and sql.startswith(self.fail_on):
            raise RuntimeError("database error")
        return [[2]] if sql.startswith("SELECT COUNT") else None

    def sql(self):
        return [command for command, _ in self.commands]


class ParseTableTests(unittest.TestCase):
    def test_rows_come_back_without_the_header(self):
        self.assertEqual(parse_table(PARENTS, TEXTS["parents"]),
                         [["1", "", "2026-01-02 03:04:05"], ["2", "1", "2026-01-03 00:00:00"]])

    def test_windows_line_endings_and_a_byte_order_mark_change_nothing(self):
        plain = parse_table(LINKS, TEXTS["links"])
        self.assertEqual(parse_table(LINKS, "\ufeff" + TEXTS["links"].replace("\n", "\r\n")), plain)
        self.assertEqual(plain[-1][-1], "false")  # no \r left on the last field

    def test_a_file_that_does_not_match_the_manifest_is_refused(self):
        bad = {
            "column renamed": "parent_id,label,amount,active\n1,a,1,true\n2,b,2,false\n",
            "columns in another order": "tag,parent_id,amount,active\na,1,1,true\nb,2,2,false\n",
            "extra column": "parent_id,tag,amount,active,note\n1,a,1,true,x\n2,b,2,false,y\n",
            "short row": "parent_id,tag,amount,active\n1,a,1\n2,b,2,false\n",
            "fewer rows than the manifest": "parent_id,tag,amount,active\n1,a,1,true\n",
            "more rows than the manifest": TEXTS["links"] + "3,c,3,true\n",
            "empty file": "",
            "text after a closing quote": 'parent_id,tag,amount,active\n1,"a"b,1,true\n2,b,2,false\n',
            "unterminated quote": 'parent_id,tag,amount,active\n1,"a,1,true\n2,b,2,false\n',
        }
        for label, text in bad.items():
            with self.subTest(label):
                with self.assertRaises(ValueError) as caught:
                    parse_table(LINKS, text)
                self.assertIn("links", str(caught.exception))


class ImportDatasetTests(unittest.TestCase):
    def test_statements_run_in_order_inside_one_transaction(self):
        conn = FakeConnection()
        self.assertEqual(import_dataset(conn, DATASET, TEXTS), {"parents": 2, "links": 2})
        self.assertEqual([statement.split(" VALUES")[0] for statement in conn.sql()], [
            "BEGIN",
            "DROP TABLE IF EXISTS links CASCADE",
            "DROP TABLE IF EXISTS parents CASCADE",
            "CREATE TABLE parents (parent_id INTEGER, boss_id INTEGER, joined_at TIMESTAMP)",
            "INSERT INTO parents",
            "CREATE TABLE links (parent_id INTEGER, tag TEXT, amount NUMERIC(10,2), active BOOLEAN)",
            "INSERT INTO links",
            "ALTER TABLE parents ADD PRIMARY KEY (parent_id)",
            "ALTER TABLE links ADD PRIMARY KEY (parent_id, tag)",
            "ALTER TABLE parents ADD CONSTRAINT fk_parents_boss_id FOREIGN KEY (boss_id) REFERENCES parents (parent_id)",
            "ALTER TABLE links ADD CONSTRAINT fk_links_parent_id FOREIGN KEY (parent_id) REFERENCES parents (parent_id)",
            "SELECT COUNT(*) FROM parents",
            "SELECT COUNT(*) FROM links",
            "COMMIT",
        ])

    def test_values_travel_as_parameters_cast_to_the_declared_type(self):
        conn = FakeConnection()
        import_dataset(conn, DATASET, TEXTS)
        sql, params = next(command for command in conn.commands if command[0].startswith("INSERT INTO links"))
        self.assertIn("CAST(:p0_2 AS NUMERIC(10,2))", sql)
        self.assertIn("CAST(:p0_3 AS BOOLEAN)", sql)
        self.assertNotIn("O'Neil", sql)
        self.assertEqual(params["p0_1"], "O'Neil")
        self.assertIsNone(params["p1_2"])  # an empty CSV value is NULL

    def test_rows_go_in_batches_of_200(self):
        table = {"name": "big", "rows": 450, "columns": [{"name": "id", "type": "INTEGER"}],
                 "primary_key": ["id"], "foreign_keys": []}
        conn = FakeConnection()
        import_dataset(conn, {"tables": [table]}, {"big": "id\n" + "".join(f"{i}\n" for i in range(450))})
        inserts = [params for sql, params in conn.commands if sql.startswith("INSERT")]
        self.assertEqual([len(params) for params in inserts], [200, 200, 50])

    def test_a_failure_at_any_step_rolls_back_and_is_not_swallowed(self):
        for step in ("DROP TABLE", "CREATE TABLE links", "INSERT INTO links", "ALTER TABLE links ADD PRIMARY",
                     "ALTER TABLE links ADD CONSTRAINT", "SELECT COUNT"):
            with self.subTest(step):
                conn = FakeConnection(fail_on=step)
                with self.assertRaises(RuntimeError):
                    import_dataset(conn, DATASET, TEXTS)
                self.assertEqual(conn.sql()[0], "BEGIN")
                self.assertEqual(conn.sql()[-1], "ROLLBACK")
                self.assertNotIn("COMMIT", conn.sql())

    def test_a_bad_or_missing_file_stops_before_any_sql(self):
        for texts in ({**TEXTS, "links": "x,y\n1,2\n"}, {"parents": TEXTS["parents"]}):
            conn = FakeConnection()
            with self.assertRaises((ValueError, KeyError)):
                import_dataset(conn, DATASET, texts)
            self.assertEqual(conn.commands, [])


if __name__ == "__main__":
    unittest.main()
