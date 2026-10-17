"""Unit tests for lambdas/shared/db.py covering local mode, validation, and secrets."""

import json
import os
import ssl
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from botocore.exceptions import ClientError
from pg8000.exceptions import DatabaseError

from lambdas.shared import db


class TestDbValidation(unittest.TestCase):
    def test_validate_user_id_success(self):
        self.assertIsNone(db.validate_user_id("3aa19eab05d4"))
        self.assertIsNone(db.validate_user_id("000000000000"))
        self.assertIsNone(db.validate_user_id("ffffffffffff"))

    def test_validate_user_id_failures(self):
        invalid_ids = [
            "3AA19EAB05D4",  # Uppercase
            "3aa19eab05d",   # 11 chars
            "3aa19eab05d45", # 13 chars
            "3aa19eab05dg",  # non-hex 'g'
            "",              # empty
            123456789012,    # int
            None,            # None
        ]
        for bad_id in invalid_ids:
            with self.subTest(bad_id=bad_id):
                with self.assertRaises(ValueError):
                    db.validate_user_id(bad_id)


class TestDbLocalMode(unittest.TestCase):
    def test_master_fails_without_local_credentials(self):
        env = {}
        with patch.dict(os.environ, env, clear=True):
            # No DB_SECRET_NAME and no LOCAL_MASTER_* -> should raise KeyError
            with self.assertRaises(KeyError):
                db.master()

    def test_user_conn_fails_without_local_password(self):
        env = {}
        with patch.dict(os.environ, env, clear=True):
            # No DB_SECRET_NAME and no LOCAL_USER_PASSWORD -> should raise KeyError
            with self.assertRaises(KeyError):
                db.user_conn("3aa19eab05d4")


class TestDbSecrets(unittest.TestCase):
    @patch("boto3.client")
    def test_create_user_secret_new(self, mock_boto_client):
        mock_sm = MagicMock()
        mock_sm.create_secret.return_value = {"ARN": "arn:aws:secretsmanager:us-east-1:123:secret:sqlpg/pg/3aa19eab05d4-abc"}
        mock_boto_client.return_value = mock_sm

        arn = db.create_user_secret("3aa19eab05d4", "test_pass_123")
        self.assertEqual(arn, "arn:aws:secretsmanager:us-east-1:123:secret:sqlpg/pg/3aa19eab05d4-abc")
        mock_sm.create_secret.assert_called_once()

    @patch("boto3.client")
    def test_create_user_secret_existing_updates_idempotently(self, mock_boto_client):
        mock_sm = MagicMock()
        error_response = {"Error": {"Code": "ResourceExistsException", "Message": "Secret exists"}}
        mock_sm.create_secret.side_effect = ClientError(error_response, "CreateSecret")
        mock_sm.describe_secret.return_value = {"ARN": "arn:aws:secretsmanager:us-east-1:123:secret:sqlpg/pg/3aa19eab05d4-existing"}
        mock_boto_client.return_value = mock_sm

        arn = db.create_user_secret("3aa19eab05d4", "test_pass_123")
        self.assertEqual(arn, "arn:aws:secretsmanager:us-east-1:123:secret:sqlpg/pg/3aa19eab05d4-existing")
        mock_sm.put_secret_value.assert_called_once()

    @patch("boto3.client")
    def test_create_user_secret_validates_id(self, mock_boto_client):
        with self.assertRaises(ValueError):
            db.create_user_secret("invalid-user-id", "test_pass")

    @patch("boto3.client")
    def test_delete_user_secret(self, mock_boto_client):
        mock_sm = MagicMock()
        mock_boto_client.return_value = mock_sm

        db.delete_user_secret("arn:test:secret")
        mock_sm.delete_secret.assert_called_once_with(
            SecretId="arn:test:secret",
            ForceDeleteWithoutRecovery=True,
        )


class TestDbCreatePlayground(unittest.TestCase):
    @patch("lambdas.shared.db.master")
    def test_create_playground_new_role(self, mock_master):
        mock_conn = MagicMock()
        mock_conn.run.side_effect = lambda sql: [] if "SELECT 1 FROM pg_roles" in sql else None
        mock_master.return_value = mock_conn

        res = db.create_playground("3aa19eab05d4", "test_pass")
        self.assertEqual(res["schema_name"], "user_3aa19eab05d4")
        self.assertEqual(res["db_role"], "r_3aa19eab05d4")

        calls = [c[0][0] for c in mock_conn.run.call_args_list]
        self.assertTrue(any("CREATE ROLE r_3aa19eab05d4" in c for c in calls))
        self.assertTrue(any("CREATE SCHEMA IF NOT EXISTS user_3aa19eab05d4" in c for c in calls))
        self.assertTrue(any("COMMIT" in c for c in calls))

    REVOKE = "REVOKE CREATE ON SCHEMA public FROM PUBLIC"

    def create_with_public_create(self, mock_master, answers):
        """Run create_playground; ``answers`` are the successive results of the check on schema public."""
        mock_conn = MagicMock()
        open_to_public = iter(answers)

        def run(sql):
            if sql == db.PUBLIC_CAN_CREATE_SQL:
                return [[next(open_to_public)]]
            return [] if "SELECT 1 FROM pg_roles" in sql else None

        mock_conn.run.side_effect = run
        mock_master.return_value = mock_conn
        db.create_playground("3aa19eab05d4", "test_pass")
        return [c[0][0] for c in mock_conn.run.call_args_list]

    @patch("lambdas.shared.db.master")
    def test_create_playground_takes_create_on_schema_public_away_from_everyone(self, mock_master):
        calls = self.create_with_public_create(mock_master, [True, True])

        # From PUBLIC, not from the tenant role: the privilege reaches a role through PUBLIC, and
        # revoking it from the role alone changes nothing (checked on PostgreSQL 16).
        revoke = calls.index(self.REVOKE)
        self.assertLess(calls.index("BEGIN"), revoke)
        self.assertLess(revoke, calls.index("COMMIT"))
        self.assertFalse([sql for sql in calls if "ON SCHEMA public FROM r_" in sql])
        # Two transactions that change one ACL at the same moment fail with "tuple concurrently
        # updated", so the change waits for a lock and the state is read again behind it.
        lock = next(i for i, sql in enumerate(calls) if "pg_advisory_xact_lock" in sql)
        checks = [i for i, sql in enumerate(calls) if sql == db.PUBLIC_CAN_CREATE_SQL]
        self.assertEqual(len(checks), 2)
        self.assertTrue(checks[0] < lock < checks[1] < revoke, calls)

    @patch("lambdas.shared.db.master")
    def test_create_playground_leaves_schema_public_alone_when_it_is_already_closed(self, mock_master):
        # The normal case. Touching the ACL here made half of eight simultaneous creations fail.
        calls = self.create_with_public_create(mock_master, [False])

        self.assertNotIn(self.REVOKE, calls)
        self.assertFalse([sql for sql in calls if "pg_advisory_xact_lock" in sql])

    @patch("lambdas.shared.db.master")
    def test_create_playground_does_not_revoke_again_after_another_request_did(self, mock_master):
        calls = self.create_with_public_create(mock_master, [True, False])  # closed while waiting for the lock

        self.assertNotIn(self.REVOKE, calls)
        self.assertEqual(calls[-1], "COMMIT")

    @patch("lambdas.shared.db.master")
    def test_create_playground_existing_role_upsert(self, mock_master):
        mock_conn = MagicMock()
        mock_conn.run.side_effect = lambda sql: [[1]] if "SELECT 1 FROM pg_roles" in sql else None
        mock_master.return_value = mock_conn

        res = db.create_playground("3aa19eab05d4", "test_pass")
        self.assertEqual(res["schema_name"], "user_3aa19eab05d4")
        self.assertEqual(res["db_role"], "r_3aa19eab05d4")

        calls = [c[0][0] for c in mock_conn.run.call_args_list]
        self.assertTrue(any("ALTER ROLE r_3aa19eab05d4 WITH PASSWORD" in c for c in calls))
        self.assertFalse(any("CREATE ROLE r_3aa19eab05d4" in c for c in calls))
        self.assertTrue(any("COMMIT" in c for c in calls))


def fake_master_conn(role_exists=True, other_owners=(), regrants=()):
    """Master connection whose catalog lookups answer as a database in the given state would.

    other_owners: roles owning objects on which the dropped role holds privileges.
    regrants: (large object oid, grantor) pairs where the grantor is not the object's owner.
    """
    conn = MagicMock()

    def run(sql, **params):
        if "FROM pg_roles" in sql:
            return [[1]] if role_exists else []
        if "FROM pg_shdepend" in sql:
            return [[owner] for owner in other_owners]
        if "aclexplode" in sql:
            return [list(pair) for pair in regrants]
        return []

    conn.run.side_effect = run
    return conn


def statements(conn):
    return [c[0][0] for c in conn.run.call_args_list]


def position(calls, prefix):
    """Index of the only statement that starts with prefix."""
    hits = [i for i, sql in enumerate(calls) if sql.startswith(prefix)]
    assert len(hits) == 1, f"expected one statement starting with {prefix!r}, got {hits} in {calls}"
    return hits[0]


class TestDbDropPlayground(unittest.TestCase):
    @patch("lambdas.shared.db.master")
    def test_drop_playground_removes_everything_the_role_owns_before_dropping_it(self, mock_master):
        mock_conn = fake_master_conn()
        mock_master.return_value = mock_conn

        db.drop_playground("3aa19eab05d4")

        calls = statements(mock_conn)
        self.assertEqual(calls[0], "BEGIN")
        self.assertEqual(calls[-1], "COMMIT")
        order = [position(calls, prefix) for prefix in (
            "GRANT r_3aa19eab05d4 TO CURRENT_USER",
            "DROP SCHEMA IF EXISTS user_3aa19eab05d4 CASCADE",
            "DROP OWNED BY r_3aa19eab05d4",
            "DROP ROLE r_3aa19eab05d4",
        )]
        self.assertEqual(order, sorted(order))
        mock_conn.close.assert_called_once()

    @patch("lambdas.shared.db.master")
    def test_drop_playground_ends_the_role_sessions_before_dropping_the_schema(self, mock_master):
        mock_conn = fake_master_conn()
        mock_master.return_value = mock_conn

        db.drop_playground("3aa19eab05d4")

        calls = statements(mock_conn)
        terminate = position(calls, "SELECT pg_terminate_backend")
        self.assertLess(position(calls, "GRANT r_3aa19eab05d4 TO CURRENT_USER"), terminate)
        self.assertLess(terminate, position(calls, "DROP SCHEMA"))
        self.assertRegex(calls[terminate], r"pg_terminate_backend\(pid, \d+\) FROM pg_stat_activity WHERE usename = :role$")
        self.assertEqual(mock_conn.run.call_args_list[terminate][1], {"role": "r_3aa19eab05d4"})

    @patch("lambdas.shared.db.master")
    def test_drop_playground_without_a_role_only_drops_the_schema(self, mock_master):
        mock_conn = fake_master_conn(role_exists=False)
        mock_master.return_value = mock_conn

        db.drop_playground("3aa19eab05d4")

        calls = statements(mock_conn)
        self.assertIn("DROP SCHEMA IF EXISTS user_3aa19eab05d4 CASCADE", calls)
        self.assertEqual(calls[-1], "COMMIT")
        for prefix in ("GRANT", "DROP OWNED", "DROP ROLE", "SELECT pg_terminate_backend"):
            self.assertFalse([sql for sql in calls if sql.startswith(prefix)], prefix)

    @patch("lambdas.shared.db.master")
    def test_drop_playground_borrows_other_tenants_privileges_only_while_revoking_their_grants(self, mock_master):
        mock_conn = fake_master_conn(other_owners=["r_0badc0de0002"])
        mock_master.return_value = mock_conn

        db.drop_playground("3aa19eab05d4")

        calls = statements(mock_conn)
        borrowed = position(calls, "GRANT r_0badc0de0002 TO CURRENT_USER")
        returned = position(calls, "REVOKE r_0badc0de0002 FROM CURRENT_USER")
        self.assertLess(borrowed, position(calls, "DROP OWNED BY r_3aa19eab05d4"))
        self.assertLess(position(calls, "DROP OWNED BY r_3aa19eab05d4"), returned)
        self.assertLess(returned, position(calls, "COMMIT"))

    @patch("lambdas.shared.db.master")
    def test_drop_playground_revokes_large_object_grants_as_their_non_owner_grantor(self, mock_master):
        mock_conn = fake_master_conn(regrants=[(16500, "r_0badc0de0002"), (16501, "r_0badc0de0002")])
        mock_master.return_value = mock_conn

        db.drop_playground("3aa19eab05d4")

        calls = statements(mock_conn)
        order = [position(calls, prefix) for prefix in (
            "GRANT r_0badc0de0002 TO CURRENT_USER",
            "SET LOCAL ROLE r_0badc0de0002",
            "REVOKE ALL ON LARGE OBJECT 16500, 16501 FROM r_3aa19eab05d4 CASCADE",
            "RESET ROLE",
            "DROP OWNED BY r_3aa19eab05d4",
            "REVOKE r_0badc0de0002 FROM CURRENT_USER",
            "DROP ROLE r_3aa19eab05d4",
        )]
        self.assertEqual(order, sorted(order))

    @patch("lambdas.shared.db.master")
    def test_drop_playground_never_acts_as_a_non_tenant_grantor(self, mock_master):
        mock_conn = fake_master_conn(regrants=[(16500, "postgres"), (16501, "r_3aa19eab05d4")])
        mock_master.return_value = mock_conn

        db.drop_playground("3aa19eab05d4")

        calls = statements(mock_conn)
        self.assertFalse([sql for sql in calls if sql.startswith(("SET LOCAL ROLE", "REVOKE ALL ON LARGE OBJECT"))])

    @patch("lambdas.shared.db.master")
    def test_drop_playground_never_interpolates_a_non_tenant_owner_name(self, mock_master):
        hostile = ['postgres', 'r_3aa19eab05d4', 'x"; DROP ROLE postgres; --', "R_0BADC0DE0002"]
        mock_conn = fake_master_conn(other_owners=hostile)
        mock_master.return_value = mock_conn

        db.drop_playground("3aa19eab05d4")

        calls = statements(mock_conn)
        grants = [sql for sql in calls if sql.startswith(("GRANT", "REVOKE"))]
        self.assertEqual(grants, ["GRANT r_3aa19eab05d4 TO CURRENT_USER"])

    @patch("lambdas.shared.db.master")
    def test_drop_playground_rolls_back_and_closes_on_error(self, mock_master):
        mock_conn = MagicMock()

        def fail_on_role(sql, **params):
            if sql.startswith("DROP ROLE"):
                raise RuntimeError("role still owns objects")
            return [[1]] if "FROM pg_roles" in sql else []

        mock_conn.run.side_effect = fail_on_role
        mock_master.return_value = mock_conn

        with self.assertRaises(RuntimeError):
            db.drop_playground("3aa19eab05d4")

        calls = [c[0][0] for c in mock_conn.run.call_args_list]
        self.assertEqual(calls[-1], "ROLLBACK")
        self.assertNotIn("COMMIT", calls)
        mock_conn.close.assert_called_once()

    @patch("lambdas.shared.db.master")
    def test_drop_playground_rejects_invalid_id_before_connecting(self, mock_master):
        for bad_id in ("", "3AA19EAB05D4", "x; DROP SCHEMA public", None):
            with self.subTest(bad_id=bad_id):
                with self.assertRaises(ValueError):
                    db.drop_playground(bad_id)
        mock_master.assert_not_called()

    @patch("lambdas.shared.db.master")
    def test_create_playground_rolls_back_and_closes_on_error(self, mock_master):
        mock_conn = MagicMock()

        def fail_on_grant(sql):
            if sql.startswith("GRANT"):
                raise RuntimeError("grant failed")
            return [] if "SELECT 1 FROM pg_roles" in sql else None

        mock_conn.run.side_effect = fail_on_grant
        mock_master.return_value = mock_conn

        with self.assertRaises(RuntimeError):
            db.create_playground("3aa19eab05d4", "test_pass")

        calls = [c[0][0] for c in mock_conn.run.call_args_list]
        self.assertEqual(calls[-1], "ROLLBACK")
        self.assertNotIn("COMMIT", calls)
        mock_conn.close.assert_called_once()


class TestDropPlaygroundWithTooManyObjects(unittest.TestCase):
    """SQLSTATE 53200: the role owns more objects than one transaction can lock."""

    ROLE = "r_3aa19eab05d4"

    def failing_transaction(self, code="53200"):
        conn = MagicMock()

        def run(sql, **params):
            if "FROM pg_roles" in sql:
                return [[1]]
            if sql.startswith("DROP SCHEMA"):
                raise DatabaseError({"C": code, "M": "out of shared memory"})
            return []

        conn.run.side_effect = run
        return conn

    def batch_connection(self, counts, role_exists=True):
        conn = MagicMock()
        remaining = iter(counts)

        def run(sql, **params):
            if "FROM pg_roles" in sql:
                return [[1]] if role_exists else []
            if sql == db.OWNED_COUNT_SQL:
                return [[next(remaining)]]
            return []

        conn.run.side_effect = run
        return conn

    @patch("lambdas.shared.db.master")
    def test_objects_are_removed_in_batches_and_then_the_drop_runs_again(self, mock_master):
        first, batches, final = self.failing_transaction(), self.batch_connection([250, 150, 50, 0]), fake_master_conn()
        mock_master.side_effect = [first, batches, final]

        db.drop_playground("3aa19eab05d4")

        self.assertEqual(statements(first)[-1], "ROLLBACK")
        batch_calls = statements(batches)
        self.assertEqual(batch_calls[1], f"GRANT {self.ROLE} TO CURRENT_USER")  # needed to drop what the role owns
        self.assertEqual(batch_calls.count(db._drop_batch_sql(self.ROLE)), 3)
        self.assertNotIn("BEGIN", batch_calls)  # each batch commits by itself, so progress survives a timeout
        self.assertEqual(statements(final)[-1], "COMMIT")
        self.assertIn(f"DROP ROLE {self.ROLE}", statements(final))
        for conn in (first, batches, final):
            conn.close.assert_called_once()

    @patch("lambdas.shared.db.master")
    def test_batches_stop_when_they_no_longer_remove_anything(self, mock_master):
        batches = self.batch_connection([40, 40])  # only kinds the batch does not drop are left
        mock_master.side_effect = [self.failing_transaction(), batches, self.failing_transaction()]

        with self.assertRaises(DatabaseError):  # the second failure is reported, not retried for ever
            db.drop_playground("3aa19eab05d4")
        self.assertEqual(statements(batches).count(db._drop_batch_sql(self.ROLE)), 1)
        self.assertEqual(mock_master.call_count, 3)

    @patch("lambdas.shared.db.master")
    def test_any_other_error_is_raised_without_batches(self, mock_master):
        mock_master.side_effect = [self.failing_transaction(code="2BP01")]

        with self.assertRaises(DatabaseError):
            db.drop_playground("3aa19eab05d4")
        self.assertEqual(mock_master.call_count, 1)

    @patch("lambdas.shared.db.master")
    def test_missing_role_has_nothing_to_remove_in_batches(self, mock_master):
        batches = self.batch_connection([], role_exists=False)
        mock_master.side_effect = [self.failing_transaction(), batches, fake_master_conn(role_exists=False)]

        db.drop_playground("3aa19eab05d4")
        self.assertEqual(len(statements(batches)), 1)  # only the look-up of the role

    def test_batch_drops_by_the_name_postgresql_quoted(self):
        sql = db._drop_batch_sql(self.ROLE)

        # A tenant picks its table names; pg_identify_object returns them quoted.
        self.assertIn("pg_identify_object(d.classid, d.objid, 0)", sql)
        self.assertIn("format('DROP %s IF EXISTS %s CASCADE', o.type, o.identity)", sql)
        self.assertIn("lo_unlink(o.objid)", sql)  # a large object has no DROP statement
        self.assertIn(f"'{self.ROLE}'::regrole", sql)
        self.assertIn(f"ORDER BY s.objid DESC LIMIT {db.DROP_BATCH_SIZE}", sql)  # dependents before what they depend on
        self.assertIn("x.deptype = 'i'", sql)                # an identity column's sequence goes with its table
        self.assertIn("EXCEPTION WHEN OTHERS THEN NULL", sql)  # one object that will not drop does not stop the batch
        self.assertNotIn(":", sql.replace("::", ""))  # nothing pg8000 would read as a :name placeholder


class TestDbSessionLimits(unittest.TestCase):
    @patch("lambdas.shared.db.connect")
    def test_user_conn_reasserts_timeout_and_search_path(self, mock_connect):
        conn = MagicMock()
        mock_connect.return_value = conn
        env = {"LOCAL_USER_PASSWORD": "pw"}
        with patch.dict(os.environ, env, clear=True):
            result = db.user_conn("3aa19eab05d4")

        self.assertIs(result, conn)
        self.assertEqual([c[0][0] for c in conn.run.call_args_list], [
            "SET statement_timeout = '10s'",
            "SET search_path = user_3aa19eab05d4",
        ])
        conn.close.assert_not_called()

    @patch("lambdas.shared.db.connect")
    def test_user_conn_closes_the_connection_if_limits_cannot_be_applied(self, mock_connect):
        conn = MagicMock()
        conn.run.side_effect = RuntimeError("boom")
        mock_connect.return_value = conn
        with patch.dict(os.environ, {"LOCAL_USER_PASSWORD": "pw"}, clear=True):
            with self.assertRaises(RuntimeError):
                db.user_conn("3aa19eab05d4")
        conn.close.assert_called_once()

    @patch("lambdas.shared.db.connect")
    @patch("lambdas.shared.db.read_secret")
    def test_user_conn_applies_limits_in_aws_mode_too(self, mock_secret, mock_connect):
        mock_secret.return_value = {"username": "r_3aa19eab05d4", "password": "pw"}
        conn = MagicMock()
        mock_connect.return_value = conn
        env = {"DB_SECRET_NAME": "sqlpg/master-credentials", "DB_HOST": "db.example"}
        with patch.dict(os.environ, env, clear=True):
            db.user_conn("3aa19eab05d4")
        self.assertEqual(conn.run.call_count, 2)


class TestRunSingleStatement(unittest.TestCase):
    def test_uses_extended_protocol_and_keeps_columns_readable(self):
        conn = MagicMock()
        context = MagicMock(rows=[[1, 2]])
        conn.execute_unnamed.return_value = context

        rows = db.run_single_statement(conn, "SELECT (ARRAY[1,2,3])[1:2]")

        self.assertEqual(rows, [[1, 2]])
        conn.execute_unnamed.assert_called_once_with("SELECT (ARRAY[1,2,3])[1:2]", ())
        conn.run.assert_not_called()
        self.assertIs(conn._context, context)  # pg8000's conn.columns reads this

    def test_returns_none_for_statements_without_a_result_set(self):
        conn = MagicMock()
        conn.execute_unnamed.return_value = MagicMock(rows=None)
        self.assertIsNone(db.run_single_statement(conn, "CREATE TABLE t (id int)"))


class TestStatementTimeLimit(unittest.TestCase):
    def test_limit_is_what_is_left_of_the_budget_in_milliseconds(self):
        conn = MagicMock()
        with patch.object(db.time, "monotonic", return_value=50.0):
            deadline = db.statement_deadline()
        with patch.object(db.time, "monotonic", return_value=53.25):
            db.limit_statement(conn, deadline)
        conn.run.assert_called_once_with("SET statement_timeout = 6750")

    def test_spent_budget_still_sets_a_limit(self):
        conn = MagicMock()
        with patch.object(db.time, "monotonic", return_value=99.0):
            db.limit_statement(conn, 50.0)
        conn.run.assert_called_once_with("SET statement_timeout = 1")  # 0 means "no limit" to PostgreSQL

    def test_budget_matches_the_role_default(self):
        self.assertEqual(db.STATEMENT_TIMEOUT, f"{db.STATEMENT_TIMEOUT_SECONDS}s")


def recording_connection(prepare_error=None):
    """A connection that logs every statement in order; a time-limit setting is logged as LIMIT."""
    conn = MagicMock()
    log = []
    conn.run.side_effect = lambda sql: log.append("LIMIT" if sql.startswith("SET statement_timeout = ") else sql)

    def extended(sql, params):
        log.append(sql)
        if sql.startswith("PREPARE") and prepare_error:
            raise prepare_error
        return MagicMock(rows=[[1]] if sql.startswith(("EXECUTE", "FETCH")) else None)

    conn.execute_unnamed.side_effect = extended
    conn.columns = [{"name": "n"}]
    return conn, log


class TestRunStatement(unittest.TestCase):
    PREPARE = "PREPARE playground_statement AS "

    def error(self, code, sql, token=None):
        detail = {"C": code, "M": "refused"}
        if token is not None:
            detail["P"] = str(len(self.PREPARE) + sql.index(token) + 1)
        return DatabaseError(detail)

    def test_plannable_statement_is_prepared_then_executed_under_a_fresh_limit(self):
        conn, log = recording_connection()
        rows = db.run_statement(conn, "INSERT INTO t VALUES (1) RETURNING id", db.statement_deadline())

        self.assertEqual(rows, [[1]])
        self.assertEqual(log, ["LIMIT", self.PREPARE + "INSERT INTO t VALUES (1) RETURNING id",
                               "LIMIT", "EXECUTE playground_statement"])

    def test_statement_prepare_does_not_take_is_sent_as_it_is(self):
        cases = {"CREATE TABLE t (id int)": "CREATE", "-- note\nDO $$ BEGIN NULL; END $$": "DO",
                 "SELECT 1; SELECT 2": None}  # several commands: PostgreSQL gives no position
        for sql, token in cases.items():
            with self.subTest(sql=sql):
                conn, log = recording_connection(self.error("42601", sql, token))
                db.run_statement(conn, sql, db.statement_deadline())
                self.assertEqual(log, ["LIMIT", self.PREPARE + sql, "LIMIT", sql])

    def test_syntax_error_at_a_semicolon_is_not_sent_as_it_is(self):
        for sql in ("; SELECT 1", "/* a */\n; UPDATE t SET v = 1", "SELECT 1 FROM ;"):
            with self.subTest(sql=sql):
                conn, log = recording_connection(self.error("42601", sql, ";"))
                with self.assertRaises(DatabaseError):
                    db.run_statement(conn, sql, db.statement_deadline())
                self.assertEqual(log, ["LIMIT", self.PREPARE + sql])

    def test_other_errors_are_the_statements_own_and_point_into_it(self):
        sql = "DELETE FROM nope"
        conn, log = recording_connection(self.error("42P01", sql, "nope"))
        with self.assertRaises(DatabaseError) as caught:
            db.run_statement(conn, sql, db.statement_deadline())

        self.assertEqual(caught.exception.args[0]["P"], str(sql.index("nope") + 1))
        self.assertEqual(log, ["LIMIT", self.PREPARE + sql])


class TestRunReadQuery(unittest.TestCase):
    def test_limit_is_set_before_the_cursor_is_declared_and_again_before_the_fetch(self):
        conn, log = recording_connection()

        self.assertEqual(db.run_read_query(conn, "SELECT 1 AS n", 5, db.statement_deadline()), ([[1]], ["n"]))
        self.assertEqual(log, [
            "BEGIN", "LIMIT", "DECLARE playground_cursor NO SCROLL CURSOR FOR SELECT 1 AS n",
            "LIMIT", "FETCH FORWARD 5 FROM playground_cursor", "COMMIT",
        ])


def environment(**changes):
    """The real environment with DB_SSL_CA_FILE unset, plus ``changes``.

    Not an empty environment: on Windows OpenSSL cannot make a TLS context without SYSTEMROOT.
    """
    base = {name: value for name, value in os.environ.items() if name != "DB_SSL_CA_FILE"}
    return patch.dict(os.environ, {**base, **changes}, clear=True)


class TestDbTls(unittest.TestCase):
    """DB_SSL_CA_FILE switches on verification of the database server's certificate."""

    BUNDLE = "lambdas/shared/rds-us-east-1-bundle.pem"
    ROOT = Path(__file__).resolve().parents[1]

    def context_for(self, env):
        with patch("pg8000.native.Connection") as connection, environment(**env):
            db.connect(user="u", password="p", host="db.example")
        return connection.call_args[1]["ssl_context"]

    def test_without_the_setting_the_driver_default_is_kept(self):
        # None lets pg8000 ask for TLS without checking who answers; local Docker has no TLS at all.
        self.assertIsNone(self.context_for({}))
        self.assertIsNone(self.context_for({"DB_SSL_CA_FILE": ""}))

    def test_ca_file_makes_the_certificate_and_the_host_name_checked(self):
        context = self.context_for({"DB_SSL_CA_FILE": str(self.ROOT / self.BUNDLE)})

        self.assertIsInstance(context, ssl.SSLContext)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)
        names = {dict(part[0] for part in ca["subject"])["commonName"] for ca in context.get_ca_certs()}
        self.assertEqual(len(names), 3)
        self.assertTrue(all(name.startswith("Amazon RDS us-east-1 Root CA") for name in names), names)

    def test_relative_path_is_taken_from_the_package_root_not_the_working_directory(self):
        elsewhere = os.getcwd()
        try:
            os.chdir(Path(__file__).resolve().parent)
            context = self.context_for({"DB_SSL_CA_FILE": self.BUNDLE})
        finally:
            os.chdir(elsewhere)
        self.assertEqual(len(context.get_ca_certs()), 3)

    def test_missing_ca_file_stops_the_connection_instead_of_going_unverified(self):
        with patch("pg8000.native.Connection") as connection, environment(DB_SSL_CA_FILE="no/such/file.pem"):
            with self.assertRaises(OSError):
                db.connect(user="u", password="p", host="db.example")
        connection.assert_not_called()


class TestRdsDiagnostic(unittest.TestCase):
    ENV = {"DB_HOST": "db.example", "DB_SECRET_NAME": "sqlpg/master-credentials"}

    def invoke(self, env, tls_rows):
        from lambdas import rds_diagnostic
        conn = MagicMock()
        conn.run.side_effect = lambda sql: tls_rows if "pg_stat_ssl" in sql else [["playground", "postgres", 1]]
        with patch.object(rds_diagnostic.db, "master", return_value=conn), environment(**env):
            response = rds_diagnostic.lambda_handler({}, None)
        conn.close.assert_called_once()
        return json.loads(response["body"])

    def test_reports_an_encrypted_connection_whose_certificate_was_not_checked(self):
        body = self.invoke(self.ENV, [[True, "TLSv1.3", "TLS_AES_256_GCM_SHA384"]])
        self.assertEqual(body["tls"], {"encrypted": True, "version": "TLSv1.3", "cipher": "TLS_AES_256_GCM_SHA384",
                                       "server_certificate_verified": False})

    def test_reports_verification_when_the_ca_file_is_set(self):
        env = {**self.ENV, "DB_SSL_CA_FILE": "lambdas/shared/rds-us-east-1-bundle.pem"}
        self.assertTrue(self.invoke(env, [[True, "TLSv1.3", "x"]])["tls"]["server_certificate_verified"])

    def test_reports_a_connection_without_tls(self):
        self.assertEqual(self.invoke(self.ENV, [[False, None, None]])["tls"]["encrypted"], False)


class TestDbSocketTimeout(unittest.TestCase):
    @patch("pg8000.native.Connection")
    def test_socket_timeout_outlasts_statement_timeout(self, mock_connection):
        db.connect(user="u", password="p", host="h")
        timeout = mock_connection.call_args[1]["timeout"]
        statement_seconds = db.STATEMENT_TIMEOUT_SECONDS
        self.assertGreater(timeout, statement_seconds)  # else a 10 s query yields a client timeout, not 57014
        self.assertLess(timeout, 15)                    # Router Lambda timeout


if __name__ == "__main__":
    unittest.main()

