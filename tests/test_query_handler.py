"""Offline tests for the SQL execution handler's guardrails (no database is contacted)."""

import json
import decimal
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from pg8000.exceptions import DatabaseError
from pg8000.core import DATA_ROW

from lambdas.query import handler

USER_ID = "3aa19eab05d4"
TIMEOUT = DatabaseError({"C": "57014", "M": "canceling statement due to statement timeout"})
PREPARE = "PREPARE playground_statement AS "
EXECUTE = "EXECUTE playground_statement"


def post(sql, **extra):
    body = {"sql": sql, **extra}
    return {
        "requestContext": {
            "http": {"method": "POST"},
            "authorizer": {"lambda": {"user_id": USER_ID}},
        },
        "rawPath": "/api/query/execute",
        "body": json.dumps(body),
    }


class FakeConnection:
    """Enough of a pg8000 native connection to catch ordering mistakes.

    Column metadata and the row count belong to the last statement only (COMMIT wipes them),
    and FETCH yields at most the number of rows it asked for.
    ``rows`` is the full result of the user's statement; None means it returns no result set.
    ``log`` keeps every statement in order, with each time-limit setting written as ``LIMIT``.
    """

    def __init__(self, rows=None, row_count=-1, declare_error=None, fetch_error=None, error=None,
                 prepare_error=None):
        self.rows, self.count = rows, row_count
        self.declare_error, self.fetch_error, self.error = declare_error, fetch_error, error
        self.prepare_error = prepare_error
        self.statements, self.simple, self.limits, self.log, self.closed = [], [], [], [], 0
        self.columns, self.row_count = None, -1
        self.message_types = {DATA_ROW: lambda data, context: context.rows.append(data)}

    def run(self, sql, **params):  # simple protocol
        self.columns, self.row_count = None, -1
        if sql.startswith("SET statement_timeout = "):
            self.limits.append(int(sql.rsplit(" ", 1)[1]))
            self.log.append("LIMIT")
            return
        self.simple.append(sql)
        self.log.append(sql)

    def execute_unnamed(self, sql, params):  # extended protocol
        self.statements.append(sql)
        self.log.append(sql)
        self.columns, self.row_count = None, -1
        if self.error:
            raise self.error
        if sql.startswith("PREPARE"):
            if self.prepare_error:
                raise self.prepare_error
            return SimpleNamespace(rows=None)
        if sql.startswith("DECLARE"):
            if self.declare_error:
                raise self.declare_error
            return SimpleNamespace(rows=None)
        if sql.startswith("FETCH"):
            if self.fetch_error:
                raise self.fetch_error
            rows = (self.rows or [])[:int(sql.split()[2])]
            self.columns, self.row_count = [{"name": "n"}], len(rows)
            return SimpleNamespace(rows=rows)
        if sql.startswith("EXPLAIN"):
            self.columns = [{"name": "QUERY PLAN"}]
            return SimpleNamespace(rows=[[[{"Plan": {}}]]])
        if self.rows is None:
            self.row_count = self.count
        else:
            self.columns, self.row_count = [{"name": "n"}], len(self.rows)
        context = SimpleNamespace(rows=None if self.rows is None else [])
        for row in self.rows or []:
            self.message_types[DATA_ROW](row, context)
        return context

    def close(self):
        self.closed += 1


class TestDisallowedPattern(unittest.TestCase):
    def test_blocks_role_and_privilege_statements_including_alter_user(self):
        blocked = [
            "ALTER USER r_3aa19eab05d4 SET statement_timeout = 0",
            "alter   user r_x password 'x'",
            "ALTER ROLE r_x SET statement_timeout = 0",
            "CREATE ROLE evil",
            "GRANT ALL ON SCHEMA public TO PUBLIC",
            "SET ROLE postgres",
        ]
        for sql in blocked:
            with self.subTest(sql=sql):
                self.assertIsNotNone(handler.DISALLOWED_PATTERN.search(sql))

    def test_allows_ordinary_student_sql(self):
        for sql in ("SELECT * FROM students", "CREATE TABLE t (id int)",
                    "SELECT 'user' AS alter_note", "SELECT (ARRAY[1,2,3])[1:2]"):
            with self.subTest(sql=sql):
                self.assertIsNone(handler.DISALLOWED_PATTERN.search(sql))


class TestExecute(unittest.TestCase):
    def run_handler(self, sql, conn, **extra):
        with patch.object(handler.db, "user_conn", return_value=conn), \
                patch.object(handler, "record_query_history") as history:
            self.history = history
            return handler.lambda_handler(post(sql, **extra), None)

    def body(self, response):
        return json.loads(response["body"])

    def test_special_numbers_are_text_in_strict_json_including_nested_values(self):
        for make_number in (float, decimal.Decimal):
            with self.subTest(number_type=make_number.__name__):
                values = [make_number(value) for value in ("NaN", "Infinity", "-Infinity")]
                conn = FakeConnection(rows=[[values, {"nested": values}, None, 1.25]])
                response = self.run_handler("SELECT special_numbers", conn)
                self.assertEqual(response["statusCode"], 200)
                body = json.loads(response["body"], parse_constant=lambda value: self.fail(value))
                expected = ["NaN", "Infinity", "-Infinity"]
                self.assertEqual(body["rows"], [[expected, {"nested": expected}, None, 1.25]])
                self.assertFalse(body["truncated"])

    def test_special_number_returning_uses_same_json_byte_budget(self):
        conn = FakeConnection(rows=[[float("inf")]] * 3)
        with patch.object(handler, "MAX_RESULT_BYTES", 14):
            response = self.run_handler("INSERT INTO t VALUES (1) RETURNING n", conn)
        self.assertEqual(response["statusCode"], 200)
        body = json.loads(response["body"], parse_constant=lambda value: self.fail(value))
        self.assertEqual(body["rows"], [["Infinity"]])
        self.assertEqual(body["total_rows"], 3)
        self.assertTrue(body["truncated"])

    def test_normal_postgres_values_keep_existing_json_types(self):
        conn = FakeConnection(rows=[[decimal.Decimal("2"), decimal.Decimal("1.25"), b"abc", True]])
        response = self.run_handler("SELECT normal_values", conn)
        self.assertEqual(self.body(response)["rows"], [[2, 1.25, "616263", True]])

    def test_read_query_is_fetched_through_a_cursor_with_a_row_limit(self):
        conn = FakeConnection(rows=[[1]])
        response = self.run_handler("SELECT 1 AS n", conn)

        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(conn.statements, [
            "DECLARE playground_cursor NO SCROLL CURSOR FOR SELECT 1 AS n",
            f"FETCH FORWARD {handler.MAX_ROWS + 1} FROM playground_cursor",
        ])
        body = self.body(response)
        self.assertEqual((body["rows"], body["columns"], body["row_count"], body["truncated"]), ([[1]], ["n"], 1, False))
        self.assertEqual(conn.closed, 1)

    def test_user_sql_never_goes_through_the_simple_protocol(self):
        conn = FakeConnection(rows=[[1]])
        self.run_handler("SELECT 1 AS n", conn)

        # conn.run(sql) uses the simple protocol, which would allow "SET ...; SELECT ...".
        self.assertEqual(conn.simple, ["BEGIN", "COMMIT"])

    def test_statements_that_start_with_a_comment_or_bracket_are_still_capped(self):
        cases = {
            "-- q1\nSELECT 1 AS n": "SELECT",
            "/* note */ SELECT 1 AS n": "SELECT",
            "  select 1 as n": "SELECT",
            "(SELECT 1 AS n)": "SELECT",
            "SELECT* FROM t": "SELECT",
            "VALUES(1),(2)": "VALUES",
            "WITH x AS (SELECT 1) SELECT * FROM x": "WITH",
            "TABLE t": "TABLE",
        }
        for sql, command in cases.items():
            with self.subTest(sql=sql):
                conn = FakeConnection(rows=[[1]])
                body = self.body(self.run_handler(sql, conn))
                self.assertTrue(conn.statements[0].startswith("DECLARE playground_cursor"), conn.statements)
                self.assertEqual(body["command"], command)

    def test_more_rows_than_the_limit_are_cut_and_flagged_without_a_total(self):
        conn = FakeConnection(rows=[[i] for i in range(5000)])
        body = self.body(self.run_handler("SELECT * FROM big", conn))

        self.assertEqual(len(body["rows"]), handler.MAX_ROWS)
        self.assertEqual(body["row_count"], handler.MAX_ROWS)
        self.assertTrue(body["truncated"])
        self.assertIsNone(body["total_rows"])  # the rest was never fetched, so the total is unknown
        self.assertEqual(self.history.call_args.kwargs["total_rows"], handler.MAX_ROWS)

    def test_exactly_the_limit_is_not_truncated(self):
        conn = FakeConnection(rows=[[i] for i in range(handler.MAX_ROWS)])
        body = self.body(self.run_handler("SELECT * FROM big", conn))

        self.assertFalse(body["truncated"])
        self.assertEqual(body["total_rows"], handler.MAX_ROWS)

    def test_wide_rows_are_cut_by_size_before_the_row_limit(self):
        wide = "x" * 10_000
        conn = FakeConnection(rows=[[i, wide] for i in range(300)])  # about 3 MB of JSON
        response = self.run_handler("SELECT * FROM wide", conn)
        body = self.body(response)

        self.assertLessEqual(len(json.dumps(body["rows"])), handler.MAX_RESULT_BYTES)
        self.assertGreater(len(body["rows"]), 150)
        self.assertEqual(body["row_count"], len(body["rows"]))
        self.assertTrue(body["truncated"])
        self.assertEqual(body["total_rows"], 300)  # all 300 were fetched, so the total is known

    def test_single_value_larger_than_the_size_limit_returns_no_rows_and_says_so(self):
        conn = FakeConnection(rows=[["y" * (handler.MAX_RESULT_BYTES + 1)]])
        body = self.body(self.run_handler("SELECT huge FROM t", conn))

        self.assertEqual((body["rows"], body["row_count"], body["truncated"], body["total_rows"]), ([], 0, True, 1))

    def test_non_ascii_text_is_measured_as_it_is_sent(self):
        thai = "\u0e01" * 1000  # sent as 6000 bytes of \uXXXX escapes
        self.assertEqual(handler.rows_that_fit([[thai]] * 10, 30_000), 4)

    def test_statement_a_cursor_cannot_hold_runs_directly(self):
        refused = DatabaseError({"C": "0A000", "M": "DECLARE CURSOR must not contain data-modifying statements in WITH"})
        conn = FakeConnection(rows=[[7]], declare_error=refused)
        sql = "WITH d AS (DELETE FROM t RETURNING *) SELECT * FROM d"
        response = self.run_handler(sql, conn)

        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(conn.statements[-2:], [PREPARE + sql, EXECUTE])
        self.assertEqual(conn.simple, ["BEGIN", "ROLLBACK"])
        self.assertEqual(self.body(response)["rows"], [[7]])

    def test_returning_keeps_a_bounded_prefix_and_reports_the_full_count(self):
        conn = FakeConnection(rows=[[i, "x" * 10000] for i in range(5000)])
        original = conn.message_types[DATA_ROW]
        body = self.body(self.run_handler("INSERT INTO t SELECT * FROM big RETURNING *", conn))
        self.assertEqual(body["total_rows"], 5000)
        self.assertTrue(body["truncated"])
        self.assertLessEqual(len(json.dumps(body["rows"])), handler.MAX_RESULT_BYTES)
        self.assertIs(conn.message_types[DATA_ROW], original)

    def test_returning_restores_the_driver_handler_after_an_error(self):
        conn = FakeConnection(error=TIMEOUT)
        original = conn.message_types[DATA_ROW]
        self.assertEqual(self.run_handler("INSERT INTO t VALUES (1) RETURNING *", conn)["statusCode"], 408)
        self.assertIs(conn.message_types[DATA_ROW], original)

    def test_timeout_while_planning_is_reported_without_running_the_statement_again(self):
        conn = FakeConnection(rows=[[1]], declare_error=TIMEOUT)
        response = self.run_handler("SELECT slow_at_plan_time()", conn)

        self.assertEqual(response["statusCode"], 408)
        self.assertEqual(len(conn.statements), 1)  # a second run would take the request past the Lambda timeout

    def test_error_while_fetching_is_reported_and_the_statement_is_not_run_again(self):
        conn = FakeConnection(fetch_error=TIMEOUT)
        response = self.run_handler("SELECT pg_sleep(12)", conn)

        self.assertEqual(response["statusCode"], 408)
        self.assertNotIn("SELECT pg_sleep(12)", conn.statements)
        self.assertEqual(conn.closed, 1)

    def test_data_change_reports_the_rows_it_affected(self):
        conn = FakeConnection(rows=None, row_count=3)
        response = self.run_handler("UPDATE t SET v = 'z' WHERE id > 1", conn)

        self.assertEqual(conn.statements, [PREPARE + "UPDATE t SET v = 'z' WHERE id > 1", EXECUTE])
        self.assertEqual(conn.simple, [])
        body = self.body(response)
        self.assertEqual((body["rows_affected"], body["rows"], body["row_count"], body["command"]), (3, [], 0, "UPDATE"))
        self.assertEqual(self.history.call_args.kwargs["total_rows"], 3)

    def test_data_change_that_matches_nothing_reports_zero_not_unknown(self):
        conn = FakeConnection(rows=None, row_count=0)
        self.assertEqual(self.body(self.run_handler("DELETE FROM t WHERE false", conn))["rows_affected"], 0)

    def test_statement_without_a_row_count_reports_none_affected_rows(self):
        conn = FakeConnection(rows=None, row_count=-1)
        self.assertIsNone(self.body(self.run_handler("CREATE TABLE t (id int)", conn))["rows_affected"])

    def test_read_query_has_no_affected_rows(self):
        conn = FakeConnection(rows=[[1]])
        self.assertIsNone(self.body(self.run_handler("SELECT 1 AS n", conn))["rows_affected"])

    def test_explain_asks_for_the_plan_without_running_the_statement(self):
        conn = FakeConnection(rows=[[1]])
        response = self.run_handler("SELECT 1 AS n", conn, explain=True)

        self.assertEqual(conn.statements[0], "EXPLAIN (FORMAT JSON) SELECT 1 AS n")  # ANALYZE would execute it a second time
        self.assertEqual(sum("SELECT 1 AS n" in sql and not sql.startswith("EXPLAIN") for sql in conn.statements), 1)
        body = self.body(response)
        self.assertEqual(body["explain"], [{"Plan": {}}])
        self.assertEqual(body["columns"], ["n"])

    def test_multi_statement_rejection_is_a_readable_400(self):
        conn = FakeConnection(error=DatabaseError({
            "C": "42601", "M": "cannot insert multiple commands into a prepared statement"}))
        response = self.run_handler("SET statement_timeout = 0; SELECT pg_sleep(60)", conn)

        self.assertEqual(response["statusCode"], 400)
        body = self.body(response)
        self.assertEqual(body["code"], "42601")
        self.assertIn("multiple commands", body["error"])

    def test_time_limit_is_set_again_before_every_statement_that_carries_user_sql(self):
        # Code the user wrote can change statement_timeout while a statement is planned, so the
        # limit set when the connection opened says nothing about the next statement.
        conn = FakeConnection(rows=[[1]])
        self.run_handler("SELECT 1 AS n", conn, explain=True)
        self.assertEqual(conn.log, [
            "LIMIT", "EXPLAIN (FORMAT JSON) SELECT 1 AS n",
            "BEGIN", "LIMIT", "DECLARE playground_cursor NO SCROLL CURSOR FOR SELECT 1 AS n",
            "LIMIT", f"FETCH FORWARD {handler.MAX_ROWS + 1} FROM playground_cursor", "COMMIT",
        ])

        conn = FakeConnection(rows=None, row_count=1)
        self.run_handler("DELETE FROM t", conn)
        self.assertEqual(conn.log, ["LIMIT", PREPARE + "DELETE FROM t", "LIMIT", EXECUTE])

    def test_statements_of_one_request_share_one_time_budget(self):
        conn = FakeConnection(rows=[[1]])
        clock = iter([100.0, 100.0, 103.0, 111.0])  # the deadline, then EXPLAIN, DECLARE and FETCH
        with patch.object(handler.db.time, "monotonic", lambda: next(clock)):
            self.run_handler("SELECT 1 AS n", conn, explain=True)

        self.assertEqual(conn.limits, [10000, 7000, 1])  # never 0, which would switch the limit off

    def test_statement_that_cannot_be_prepared_runs_directly(self):
        # PREPARE takes SELECT, INSERT, UPDATE, DELETE and MERGE only; the rest fails its grammar.
        refused = DatabaseError({"C": "42601", "M": 'syntax error at or near "CREATE"', "P": str(len(PREPARE) + 1)})
        conn = FakeConnection(rows=None, prepare_error=refused)
        response = self.run_handler("CREATE TABLE t (id int)", conn)

        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(conn.log, ["LIMIT", PREPARE + "CREATE TABLE t (id int)", "LIMIT", "CREATE TABLE t (id int)"])

    def test_statement_behind_an_empty_statement_is_never_sent_directly(self):
        # "; DELETE ..." fails PREPARE at the semicolon, yet alone it is an ordinary DELETE that
        # PostgreSQL plans and runs in two messages, which is the gap the limit can be lost in.
        sql = "/* note */ ; DELETE FROM t"
        refused = DatabaseError({"C": "42601", "M": 'syntax error at or near ";"',
                                 "P": str(len(PREPARE) + sql.index(";") + 1)})
        conn = FakeConnection(rows=None, row_count=1, prepare_error=refused)
        response = self.run_handler(sql, conn)

        self.assertEqual(response["statusCode"], 400)
        self.assertEqual(conn.statements, [PREPARE + sql])

    def test_leading_semicolons_are_dropped_before_the_statement_runs(self):
        conn = FakeConnection(rows=None, row_count=1)
        response = self.run_handler(" ;; \n; DELETE FROM t;", conn)

        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(conn.statements, [PREPARE + "DELETE FROM t;", EXECUTE])

    def test_error_position_points_into_the_users_own_sql(self):
        sql = "UPDATE nope SET v = 1"
        missing = DatabaseError({"C": "42P01", "M": 'relation "nope" does not exist',
                                 "P": str(len(PREPARE) + sql.index("nope") + 1)})
        conn = FakeConnection(prepare_error=missing)
        response = self.run_handler(sql, conn)

        self.assertEqual(response["statusCode"], 400)
        self.assertEqual(self.body(response)["position"], str(sql.index("nope") + 1))
        self.assertEqual(conn.statements, [PREPARE + sql])  # not run a second time

    def test_unexpected_error_is_not_sent_to_the_client_or_the_history(self):
        secret_text = "connection to db.internal failed for arn:aws:secretsmanager:x"
        context = SimpleNamespace(aws_request_id="req-42")
        with patch.object(handler.db, "user_conn", side_effect=RuntimeError(secret_text)), \
                patch.object(handler, "record_query_history") as history, \
                self.assertLogs(handler.logger, level="ERROR") as logs:
            response = handler.lambda_handler(post("SELECT 1"), context)

        self.assertEqual(response["statusCode"], 500)
        self.assertEqual(self.body(response), {"status": "error", "error": "Internal error (request ID req-42)"})
        self.assertNotIn("db.internal", str(history.call_args))  # the user can read the history
        self.assertIn(secret_text, "\n".join(logs.output))

    def test_blocked_statement_never_opens_a_connection(self):
        with patch.object(handler.db, "user_conn") as open_conn, \
                patch.object(handler, "record_query_history"):
            response = handler.lambda_handler(post("ALTER USER r_x SET statement_timeout = 0"), None)
        self.assertEqual(response["statusCode"], 403)
        open_conn.assert_not_called()


if __name__ == "__main__":
    unittest.main()
