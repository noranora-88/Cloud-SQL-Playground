"""Run from the repository root: python -m lambdas.dataset.test_importer

Checks import_csv, the importer for one CSV with inferred column types. The sample datasets are
checked in tests/test_dataset_files.py and their importer in tests/test_dataset_importer.py.
"""

from lambdas.dataset.importer import import_csv


class FakeConnection:
    def __init__(self):
        self.commands = []

    def run(self, sql, **params):
        self.commands.append((sql, params))


for table, text in [("bad;name", "id\n1"), ("good", "id,id\n1,2"), ("good", "id,name\n1")]:
    conn = FakeConnection()
    try:
        import_csv(conn, table, text)
    except ValueError:
        assert not conn.commands
    else:
        raise AssertionError("invalid CSV accepted")

conn = FakeConnection()
assert import_csv(conn, "safe", "id,name\n1,O'Neil\n2,") == 2
sql, params = next((sql, params) for sql, params in conn.commands if sql.startswith("INSERT"))
assert "O'Neil" not in sql and "O'Neil" in params.values() and None in params.values()

class FailingConnection(FakeConnection):
    def run(self, sql, **params):
        super().run(sql, **params)
        if sql.startswith("INSERT"):
            raise RuntimeError("database error")


conn = FailingConnection()
try:
    import_csv(conn, "safe", "id\n1")
except RuntimeError:
    assert conn.commands[-1][0] == "ROLLBACK"
else:
    raise AssertionError("failed import did not roll back")

print("Importer: OK")
