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


UID = "3aa19eab05d4"
TENANT = "stu_3aa19eab05d4"


class TestTenantName(unittest.TestCase):
    def test_role_and_database_share_one_name_with_the_kind_as_prefix(self):
        self.assertEqual(db.tenant_name(UID), TENANT)
        self.assertEqual(db.tenant_name(UID, "instructor"), "ins_3aa19eab05d4")  # reserved, not used yet
        self.assertRegex(db.tenant_name(UID), db.TENANT_NAME_RE)

    def test_a_bad_id_never_becomes_a_name(self):
        for bad_id in ("", "3AA19EAB05D4", "x; DROP DATABASE postgres", None):
            with self.subTest(bad_id=bad_id):
                with self.assertRaises(ValueError):
                    db.tenant_name(bad_id)

    def test_an_unknown_kind_is_refused(self):
        with self.assertRaises(KeyError):
            db.tenant_name(UID, "admin")


class FakeCluster:
    """Master connections that answer catalog look-ups like a cluster in the given state.

    Each connection records its statements together with the database it was opened to
    (None = the master's own database).
    """

    def __init__(self, roles=(), databases=(), role_databases=(), owners=None, regrants=None,
                 public_create=None, fail=None, fail_once=None, owned_counts=()):
        self.roles, self.databases = set(roles), set(databases)
        self.role_databases = list(role_databases)
        self.owners = owners or {}        # database -> owners of objects the role holds privileges on
        self.regrants = regrants or {}    # database -> [(large object oid, grantor)]
        self.public_create = iter(public_create or [])
        self.fail = fail or {}            # statement prefix -> exception
        self.fail_once = dict(fail_once or {})  # statement prefix -> exceptions raised in turn
        self.owned_counts = iter(owned_counts)  # answers to OWNED_COUNT_SQL, in turn
        self.log = []                     # (database, sql)
        self.connections = []

    def master(self, database=None):
        conn = MagicMock()

        def run(sql, **params):
            self.log.append((database, sql))
            for prefix, exc in self.fail.items():
                if sql.startswith(prefix):
                    raise exc
            for prefix, queue in self.fail_once.items():
                if sql.startswith(prefix) and queue:
                    raise queue.pop(0)
            if sql == db.OWNED_COUNT_SQL:
                return [[next(self.owned_counts)]]
            if sql == db.ROLE_EXISTS_SQL:
                return [[1]] if params["role"] in self.roles else []
            if sql == db.DATABASE_EXISTS_SQL:
                return [[1]] if params["name"] in self.databases else []
            if sql == db.PUBLIC_CAN_CREATE_SQL:
                return [[next(self.public_create, False)]]
            if sql == "SELECT current_database()":
                return [["playground"]]
            if sql == db.ROLE_DATABASES_SQL:
                return [[name] for name in self.role_databases]
            if sql == db.PRIVILEGE_OWNERS_SQL:
                return [[owner] for owner in self.owners.get(database, ())]
            if sql == db.LARGE_OBJECT_REGRANTS_SQL:
                return [list(pair) for pair in self.regrants.get(database, ())]
            return []

        conn.run.side_effect = run
        self.connections.append((database, conn))
        return conn

    def statements(self, database="any"):
        return [sql for where, sql in self.log if database == "any" or where == database]

    def all_closed(self):
        return all(conn.close.call_count == 1 for _, conn in self.connections)


def position(calls, prefix):
    """Index of the only statement that starts with prefix."""
    hits = [i for i, sql in enumerate(calls) if sql.startswith(prefix)]
    assert len(hits) == 1, f"expected one statement starting with {prefix!r}, got {hits} in {calls}"
    return hits[0]


def in_order(test, calls, prefixes):
    order = [position(calls, prefix) for prefix in prefixes]
    test.assertEqual(order, sorted(order), calls)


class TestDbCreatePlayground(unittest.TestCase):
    def create(self, cluster, password="test_pass"):
        with patch("lambdas.shared.db.master", side_effect=cluster.master):
            return db.create_playground(UID, password)

    def test_new_tenant_gets_a_role_and_its_own_database_copied_from_the_template(self):
        cluster = FakeCluster(databases=[db.TEMPLATE_DATABASE])
        result = self.create(cluster)

        self.assertEqual(result, {"database_name": TENANT, "schema_name": "workspace", "db_role": TENANT})
        home = cluster.statements(None)
        in_order(self, home, (
            f"CREATE ROLE {TENANT} WITH LOGIN PASSWORD",
            f"ALTER ROLE {TENANT} SET search_path = workspace",
            f"ALTER ROLE {TENANT} SET statement_timeout = '10s'",
            f"CREATE DATABASE {TENANT} TEMPLATE stu_template ALLOW_CONNECTIONS false",
            f"REVOKE ALL ON DATABASE {TENANT} FROM PUBLIC",
            f"GRANT CONNECT, TEMPORARY ON DATABASE {TENANT} TO {TENANT}",
            # Opened only after PUBLIC lost CONNECT: a crash in between leaves a closed database.
            f"ALTER DATABASE {TENANT} ALLOW_CONNECTIONS true",
        ))
        self.assertIn("CONNECTION LIMIT 3", home[position(home, "CREATE ROLE")])
        self.assertNotIn("BEGIN", home)  # CREATE DATABASE cannot run inside a transaction
        inside = cluster.statements(TENANT)
        self.assertEqual(inside[0], "BEGIN")
        self.assertEqual(inside[-1], "COMMIT")
        in_order(self, inside, (
            "CREATE SCHEMA IF NOT EXISTS workspace",
            f"GRANT USAGE, CREATE ON SCHEMA workspace TO {TENANT}",
        ))
        self.assertTrue(cluster.all_closed())

    def test_without_the_template_the_database_is_copied_from_template0(self):
        cluster = FakeCluster()
        with self.assertLogs("lambdas.shared.db", "WARNING"):
            self.create(cluster)
        self.assertIn(f"CREATE DATABASE {TENANT} TEMPLATE template0 ALLOW_CONNECTIONS false", cluster.statements(None))

    def test_a_retry_finishes_a_tenant_that_was_partly_created(self):
        cluster = FakeCluster(roles=[TENANT], databases=[TENANT, db.TEMPLATE_DATABASE])
        self.create(cluster)

        home = cluster.statements(None)
        self.assertEqual(len([sql for sql in home if sql.startswith(f"ALTER ROLE {TENANT} WITH PASSWORD")]), 1)
        self.assertFalse([sql for sql in home if sql.startswith(("CREATE ROLE", "CREATE DATABASE"))])
        # Access and the workspace are set every time, so a run that stopped half way is completed.
        self.assertIn(f"REVOKE ALL ON DATABASE {TENANT} FROM PUBLIC", home)
        self.assertIn("CREATE SCHEMA IF NOT EXISTS workspace", cluster.statements(TENANT))

    def test_no_copy_is_made_while_the_template_is_being_rebuilt(self):
        cluster = FakeCluster(databases=[db.TEMPLATE_STAGING_DATABASE])
        with self.assertRaisesRegex(RuntimeError, "rebuilt"):
            self.create(cluster)
        self.assertFalse([sql for sql in cluster.statements() if sql.startswith("CREATE DATABASE")])

    def test_a_database_that_appeared_meanwhile_is_not_an_error(self):
        cluster = FakeCluster(fail={"CREATE DATABASE": DatabaseError({"C": "42P04", "M": "exists"})})
        with self.assertLogs("lambdas.shared.db", "WARNING"):
            self.create(cluster)
        self.assertIn(f"GRANT CONNECT, TEMPORARY ON DATABASE {TENANT} TO {TENANT}", cluster.statements(None))

    def test_any_other_create_database_error_stops_and_closes(self):
        cluster = FakeCluster(databases=[db.TEMPLATE_DATABASE],
                              fail={"CREATE DATABASE": DatabaseError({"C": "55006", "M": "template in use"})})
        with self.assertRaises(DatabaseError):
            self.create(cluster)
        self.assertEqual(cluster.statements(TENANT), [])
        self.assertTrue(cluster.all_closed())

    def test_a_failed_workspace_step_rolls_back_and_closes(self):
        cluster = FakeCluster(databases=[db.TEMPLATE_DATABASE], fail={"GRANT USAGE": RuntimeError("grant failed")})
        with self.assertRaises(RuntimeError):
            self.create(cluster)
        inside = cluster.statements(TENANT)
        self.assertEqual(inside[-1], "ROLLBACK")
        self.assertNotIn("COMMIT", inside)
        self.assertTrue(cluster.all_closed())

    def test_a_bad_id_is_refused_before_connecting(self):
        cluster = FakeCluster()
        with self.assertRaises(ValueError):
            with patch("lambdas.shared.db.master", side_effect=cluster.master):
                db.create_playground("x; DROP ROLE postgres", "pw")
        self.assertEqual(cluster.log, [])

    REVOKE = "REVOKE CREATE ON SCHEMA public FROM PUBLIC"

    def test_schema_public_of_the_new_database_is_closed_to_everyone(self):
        cluster = FakeCluster(databases=[db.TEMPLATE_DATABASE], public_create=[True, True])
        self.create(cluster)
        inside = cluster.statements(TENANT)
        # From PUBLIC, not from the tenant role: the privilege reaches a role through PUBLIC.
        revoke = inside.index(self.REVOKE)
        self.assertLess(inside.index("BEGIN"), revoke)
        self.assertLess(revoke, inside.index("COMMIT"))
        lock = next(i for i, sql in enumerate(inside) if "pg_advisory_xact_lock" in sql)
        checks = [i for i, sql in enumerate(inside) if sql == db.PUBLIC_CAN_CREATE_SQL]
        self.assertTrue(checks[0] < lock < checks[1] < revoke, inside)

    def test_schema_public_is_left_alone_when_it_is_already_closed(self):
        cluster = FakeCluster(databases=[db.TEMPLATE_DATABASE], public_create=[False])
        self.create(cluster)
        self.assertNotIn(self.REVOKE, cluster.statements())
        self.assertFalse([sql for sql in cluster.statements() if "pg_advisory_xact_lock" in sql])


class TestDbResetPlayground(unittest.TestCase):
    def reset(self, cluster):
        with patch("lambdas.shared.db.master", side_effect=cluster.master):
            db.reset_playground(UID)

    def test_reset_replaces_the_database_and_keeps_the_role(self):
        cluster = FakeCluster(roles=[TENANT], databases=[TENANT, db.TEMPLATE_DATABASE])
        self.reset(cluster)

        home = cluster.statements(None)
        in_order(self, home, (
            f"GRANT {TENANT} TO CURRENT_USER",
            f"DROP DATABASE IF EXISTS {TENANT} WITH (FORCE)",
            f"REVOKE ALL ON DATABASE {TENANT} FROM PUBLIC",
            f"GRANT CONNECT, TEMPORARY ON DATABASE {TENANT} TO {TENANT}",
        ))
        self.assertFalse([sql for sql in home if sql.startswith(("DROP ROLE", "ALTER ROLE", "CREATE ROLE"))])
        self.assertIn("CREATE SCHEMA IF NOT EXISTS workspace", cluster.statements(TENANT))
        self.assertTrue(cluster.all_closed())

    def test_reset_without_a_playground_changes_nothing(self):
        cluster = FakeCluster()
        with self.assertRaises(LookupError):
            self.reset(cluster)
        self.assertFalse([sql for sql in cluster.statements() if sql.startswith("DROP")])


class TestDbDropPlayground(unittest.TestCase):
    def drop(self, cluster):
        with patch("lambdas.shared.db.master", side_effect=cluster.master):
            db.drop_playground(UID)

    def test_drop_removes_the_database_then_what_the_role_holds_then_the_role(self):
        cluster = FakeCluster(roles=[TENANT], role_databases=["stu_0badc0de0002", "playground"])
        self.drop(cluster)

        everything = cluster.statements()
        in_order(self, everything, (
            f"GRANT {TENANT} TO CURRENT_USER",
            f"DROP DATABASE IF EXISTS {TENANT} WITH (FORCE)",
            "SELECT pg_terminate_backend",
            f"DROP ROLE IF EXISTS {TENANT}",
        ))
        # Released in the other tenant's database and once in the master's own database (which
        # also covers shared objects); the master's database is not listed twice.
        other = cluster.statements("stu_0badc0de0002")
        self.assertEqual((other[0], other[-1]), ("BEGIN", "COMMIT"))
        self.assertIn(f"DROP OWNED BY {TENANT}", other)
        home_releases = [sql for where, sql in cluster.log if where is None and sql == f"DROP OWNED BY {TENANT}"]
        self.assertEqual(len(home_releases), 1)
        self.assertNotIn("playground", [where for where, _ in cluster.log])
        self.assertLess(max(i for i, sql in enumerate(everything) if sql.startswith("DROP OWNED")),
                        position(everything, "DROP ROLE"))
        self.assertTrue(cluster.all_closed())

    def test_sessions_elsewhere_are_ended_by_role_name(self):
        cluster = FakeCluster(roles=[TENANT])
        self.drop(cluster)
        terminate = next(sql for sql in cluster.statements() if sql.startswith("SELECT pg_terminate_backend"))
        self.assertRegex(terminate, r"pg_terminate_backend\(pid, \d+\) FROM pg_stat_activity WHERE usename = :role$")

    def test_without_a_role_only_the_database_is_dropped(self):
        cluster = FakeCluster()
        self.drop(cluster)
        self.assertIn(f"DROP DATABASE IF EXISTS {TENANT} WITH (FORCE)", cluster.statements())
        for prefix in ("GRANT", "DROP OWNED", "DROP ROLE", "SELECT pg_terminate_backend"):
            self.assertFalse([sql for sql in cluster.statements() if sql.startswith(prefix)], prefix)

    def test_privileges_of_another_tenant_are_borrowed_only_while_its_grants_are_revoked(self):
        other = "stu_0badc0de0002"
        cluster = FakeCluster(roles=[TENANT], role_databases=[other], owners={other: [other]})
        self.drop(cluster)
        inside = cluster.statements(other)
        in_order(self, inside, (
            f"GRANT {other} TO CURRENT_USER",
            f"DROP OWNED BY {TENANT}",
            f"REVOKE {other} FROM CURRENT_USER",
            "COMMIT",
        ))

    def test_large_object_grants_are_revoked_as_their_non_owner_grantor(self):
        other = "stu_0badc0de0002"
        cluster = FakeCluster(roles=[TENANT], role_databases=[other],
                              regrants={other: [(16500, other), (16501, other)]})
        self.drop(cluster)
        in_order(self, cluster.statements(other), (
            f"GRANT {other} TO CURRENT_USER",
            f"SET LOCAL ROLE {other}",
            f"REVOKE ALL ON LARGE OBJECT 16500, 16501 FROM {TENANT} CASCADE",
            "RESET ROLE",
            f"DROP OWNED BY {TENANT}",
            f"REVOKE {other} FROM CURRENT_USER",
        ))

    def test_never_acts_as_a_grantor_that_is_not_a_tenant(self):
        cluster = FakeCluster(roles=[TENANT], regrants={None: [(16500, "postgres"), (16501, TENANT)]})
        self.drop(cluster)
        self.assertFalse([sql for sql in cluster.statements()
                          if sql.startswith(("SET LOCAL ROLE", "REVOKE ALL ON LARGE OBJECT"))])

    def test_never_puts_a_name_that_is_not_a_tenant_into_sql(self):
        hostile = ["postgres", TENANT, 'x"; DROP ROLE postgres; --', "STU_0BADC0DE0002", "r_0badc0de00022"]
        cluster = FakeCluster(roles=[TENANT], owners={None: hostile})
        self.drop(cluster)
        grants = [sql for sql in cluster.statements() if sql.startswith(("GRANT", "REVOKE"))]
        self.assertEqual(grants, [f"GRANT {TENANT} TO CURRENT_USER"])

    def test_a_tenant_of_the_old_design_is_removed_too(self):
        legacy = f"r_{UID}"
        cluster = FakeCluster(roles=[legacy, TENANT], owners={None: ["r_0badc0de0002"]})
        self.drop(cluster)

        everything = cluster.statements()
        in_order(self, everything, (
            f"GRANT {legacy} TO CURRENT_USER",
            f"DROP SCHEMA IF EXISTS user_{UID} CASCADE",
            f"DROP OWNED BY {legacy}",
            f"DROP ROLE IF EXISTS {legacy}",
            f"DROP DATABASE IF EXISTS {TENANT} WITH (FORCE)",
            f"DROP ROLE IF EXISTS {TENANT}",
        ))
        # An old-design tenant that granted privileges to it is borrowed like a current one.
        self.assertIn("GRANT r_0badc0de0002 TO CURRENT_USER", everything)

    def test_without_an_old_design_role_only_the_old_schema_name_is_dropped_if_present(self):
        cluster = FakeCluster(roles=[TENANT])
        self.drop(cluster)
        self.assertIn(f"DROP SCHEMA IF EXISTS user_{UID} CASCADE", cluster.statements(None))
        legacy_role_steps = (f"GRANT r_{UID}", f"DROP OWNED BY r_{UID}", f"DROP ROLE IF EXISTS r_{UID}")
        self.assertFalse([sql for sql in cluster.statements() if sql.startswith(legacy_role_steps)])

    def test_an_old_schema_too_big_for_one_transaction_is_removed_in_batches(self):
        legacy = f"r_{UID}"
        full = DatabaseError({"C": "53200", "M": "out of shared memory"})
        cluster = FakeCluster(roles=[legacy, TENANT], fail_once={"DROP SCHEMA": [full]},
                              owned_counts=[250, 150, 50, 0])
        self.drop(cluster)

        everything = cluster.statements()
        batch = db._drop_batch_sql(legacy)
        self.assertEqual(everything.count(batch), 3)
        self.assertEqual(everything.count(f"DROP SCHEMA IF EXISTS user_{UID} CASCADE"), 2)
        last_batch = max(i for i, sql in enumerate(everything) if sql == batch)
        retry = max(i for i, sql in enumerate(everything) if sql.startswith("DROP SCHEMA"))
        self.assertLess(last_batch, retry)
        self.assertNotIn("BEGIN", everything[:retry])  # each batch commits by itself
        in_order(self, everything[retry:], (f"DROP OWNED BY {legacy}", f"DROP ROLE IF EXISTS {legacy}",
                                            f"DROP DATABASE IF EXISTS {TENANT} WITH (FORCE)"))
        self.assertTrue(cluster.all_closed())

    def test_old_schema_batches_stop_when_they_remove_nothing_and_the_error_is_raised(self):
        def full():
            return DatabaseError({"C": "53200", "M": "out of shared memory"})
        cluster = FakeCluster(roles=[f"r_{UID}", TENANT], fail_once={"DROP SCHEMA": [full(), full()]},
                              owned_counts=[40, 40])
        with self.assertRaises(DatabaseError):
            self.drop(cluster)
        self.assertEqual(cluster.statements().count(db._drop_batch_sql(f"r_{UID}")), 1)
        self.assertFalse([sql for sql in cluster.statements() if sql.startswith(("DROP DATABASE", "DROP ROLE"))])
        self.assertTrue(cluster.all_closed())

    def test_other_errors_on_the_old_schema_are_raised_without_batches(self):
        busy = DatabaseError({"C": "2BP01", "M": "cannot drop schema because other objects depend on it"})
        cluster = FakeCluster(roles=[f"r_{UID}", TENANT], fail_once={"DROP SCHEMA": [busy]})
        with self.assertRaises(DatabaseError):
            self.drop(cluster)
        self.assertNotIn(db.OWNED_COUNT_SQL, cluster.statements())

    def test_without_an_old_role_a_full_lock_table_is_raised(self):
        full = DatabaseError({"C": "53200", "M": "out of shared memory"})
        cluster = FakeCluster(roles=[TENANT], fail_once={"DROP SCHEMA": [full]})
        with self.assertRaises(DatabaseError):
            self.drop(cluster)
        self.assertNotIn(db.OWNED_COUNT_SQL, cluster.statements())

    def test_old_schema_batch_drops_by_the_name_postgresql_quoted(self):
        role = f"r_{UID}"
        sql = db._drop_batch_sql(role)
        self.assertIn("pg_identify_object(d.classid, d.objid, 0)", sql)
        self.assertIn("format('DROP %s IF EXISTS %s CASCADE', o.type, o.identity)", sql)
        self.assertIn("lo_unlink(o.objid)", sql)
        self.assertIn(f"'{role}'::regrole", sql)
        self.assertIn(f"ORDER BY s.objid DESC LIMIT {db.DROP_BATCH_SIZE}", sql)
        self.assertIn("x.deptype = 'i'", sql)
        self.assertIn("EXCEPTION WHEN OTHERS THEN NULL", sql)
        self.assertNotIn(":", sql.replace("::", ""))  # nothing pg8000 would read as a :name placeholder

    def test_a_failed_release_rolls_back_and_keeps_the_role(self):
        cluster = FakeCluster(roles=[TENANT], fail={"DROP OWNED": RuntimeError("still owns objects")})
        with self.assertRaises(RuntimeError):
            self.drop(cluster)
        self.assertEqual(cluster.statements()[-1], "ROLLBACK")
        self.assertFalse([sql for sql in cluster.statements() if sql.startswith("DROP ROLE")])
        self.assertTrue(cluster.all_closed())

    def test_a_bad_id_is_refused_before_connecting(self):
        cluster = FakeCluster()
        for bad_id in ("", "3AA19EAB05D4", "x; DROP SCHEMA public", None):
            with self.subTest(bad_id=bad_id):
                with self.assertRaises(ValueError):
                    with patch("lambdas.shared.db.master", side_effect=cluster.master):
                        db.drop_playground(bad_id)
        self.assertEqual(cluster.log, [])


class TestDbMasterDatabase(unittest.TestCase):
    @patch("lambdas.shared.db.connect")
    def test_master_opens_its_own_database_unless_told_otherwise(self, mock_connect):
        env = {"LOCAL_MASTER_USER": "m", "LOCAL_MASTER_PASSWORD": "p", "LOCAL_MASTER_DATABASE": "playground"}
        with patch.dict(os.environ, env, clear=True):
            db.master()
            db.master(database=TENANT)
        self.assertEqual([c.kwargs["database"] for c in mock_connect.call_args_list], ["playground", TENANT])

    @patch("lambdas.shared.db.connect")
    @patch("lambdas.shared.db.read_secret")
    def test_aws_master_uses_db_name_unless_told_otherwise(self, mock_secret, mock_connect):
        mock_secret.return_value = {"username": "admin", "password": "pw"}
        env = {"DB_SECRET_NAME": "sqlpg/master-credentials", "DB_HOST": "db.example"}
        with patch.dict(os.environ, env, clear=True):
            db.master()
            db.master(database=TENANT)
        # None makes connect() fall back to DB_NAME.
        self.assertEqual([c.kwargs["database"] for c in mock_connect.call_args_list], [None, TENANT])


class TestDbSessionLimits(unittest.TestCase):
    @patch("lambdas.shared.db.connect")
    def test_user_conn_opens_the_tenant_database_and_reasserts_the_limits(self, mock_connect):
        conn = MagicMock()
        mock_connect.return_value = conn
        env = {"LOCAL_USER_PASSWORD": "pw"}
        with patch.dict(os.environ, env, clear=True):
            result = db.user_conn(UID)

        self.assertIs(result, conn)
        kwargs = mock_connect.call_args.kwargs
        self.assertEqual((kwargs["user"], kwargs["database"]), (TENANT, TENANT))
        self.assertEqual([c[0][0] for c in conn.run.call_args_list], [
            "SET statement_timeout = '10s'",
            "SET search_path = workspace",
        ])
        conn.close.assert_not_called()

    @patch("lambdas.shared.db.connect")
    def test_user_conn_closes_the_connection_if_limits_cannot_be_applied(self, mock_connect):
        conn = MagicMock()
        conn.run.side_effect = RuntimeError("boom")
        mock_connect.return_value = conn
        with patch.dict(os.environ, {"LOCAL_USER_PASSWORD": "pw"}, clear=True):
            with self.assertRaises(RuntimeError):
                db.user_conn(UID)
        conn.close.assert_called_once()

    @patch("lambdas.shared.db.connect")
    @patch("lambdas.shared.db.read_secret")
    def test_user_conn_in_aws_mode_takes_user_and_database_from_the_tenant_secret(self, mock_secret, mock_connect):
        mock_secret.return_value = {"username": TENANT, "database": TENANT, "password": "pw"}
        conn = MagicMock()
        mock_connect.return_value = conn
        env = {"DB_SECRET_NAME": "sqlpg/master-credentials", "DB_HOST": "db.example"}
        with patch.dict(os.environ, env, clear=True):
            db.user_conn(UID)
        mock_secret.assert_called_once_with(f"sqlpg/pg/{UID}")
        kwargs = mock_connect.call_args.kwargs
        self.assertEqual((kwargs["user"], kwargs["database"], kwargs["host"]), (TENANT, TENANT, "db.example"))
        self.assertEqual(conn.run.call_count, 2)

    @patch("boto3.client")
    def test_tenant_secret_names_the_role_and_the_database(self, mock_boto_client):
        mock_sm = MagicMock()
        mock_sm.create_secret.return_value = {"ARN": "arn:test"}
        mock_boto_client.return_value = mock_sm
        db.create_user_secret(UID, "pw")
        payload = json.loads(mock_sm.create_secret.call_args.kwargs["SecretString"])
        self.assertEqual(payload, {"username": TENANT, "database": TENANT, "password": "pw"})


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

