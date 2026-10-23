"""Offline tests for POST /session provisioning; no AWS credentials or database required."""

import json
import os
import unittest
from unittest.mock import MagicMock, patch

from botocore.exceptions import ClientError

from lambdas.session import lambda_function as session
from lambdas.shared import lifecycle

UID = "a11111111111"


def refused():
    return ClientError({"Error": {"Code": "ConditionalCheckFailedException", "Message": "test"}}, "PutItem")


class FakeTable:
    """One DynamoDB table that applies the conditions provisioning writes with."""

    def __init__(self, item=None):
        self.item = item
        self.puts = []

    def get_item(self, Key, **kwargs):
        return {"Item": dict(self.item)} if self.item else {}

    def put_item(self, Item, ConditionExpression, ExpressionAttributeNames, ExpressionAttributeValues):
        values = ExpressionAttributeValues
        if ConditionExpression == "attribute_not_exists(user_id) OR (#s = :creating AND create_until < :now)":
            free = self.item is None or (
                self.item["status"] == "CREATING" and self.item["create_until"] < values[":now"])
        elif ConditionExpression == "#s = :creating AND create_token = :token":
            free = bool(self.item) and self.item["status"] == "CREATING" \
                and self.item.get("create_token") == values[":token"]
        else:
            raise AssertionError(f"unexpected condition: {ConditionExpression}")
        if not free:
            raise refused()
        self.item = dict(Item)
        self.puts.append(Item["status"])

    def delete_item(self, Key, ConditionExpression=None, ExpressionAttributeNames=None, ExpressionAttributeValues=None):
        if ConditionExpression is None:  # unconditional delete of the record
            self.item = None
            return
        assert ConditionExpression == "#s = :creating AND create_token = :token", ConditionExpression
        if not self.item or self.item["status"] != "CREATING" \
                or self.item.get("create_token") != ExpressionAttributeValues[":token"]:
            raise refused()
        self.item = None


PLAYGROUND = {"database_name": f"stu_{UID}", "schema_name": "workspace", "db_role": f"stu_{UID}"}


class ProvisioningTests(unittest.TestCase):
    def setUp(self):
        self.table = FakeTable()
        self.db = MagicMock()
        self.db.create_user_secret.return_value = "arn:secret"
        self.db.create_playground.return_value = PLAYGROUND
        for patcher in (patch.object(lifecycle, "table", return_value=self.table),
                        patch.object(session, "db", self.db),
                        patch("time.time", return_value=10000)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_new_user_gets_an_active_playground_after_a_reservation(self):
        item = session.provision_aws_database(UID)

        self.assertEqual(item["status"], "ACTIVE")
        self.assertEqual(self.table.puts, ["CREATING", "ACTIVE"])
        self.assertEqual(self.table.item, item)  # no reservation fields are left on the record
        self.db.create_user_secret.assert_called_once()
        self.db.create_playground.assert_called_once()

    def test_active_playground_is_returned_without_creating_anything(self):
        self.table.item = {"user_id": UID, "status": "ACTIVE", "created_at": 1, "last_active_at": 2,
                           "database_name": f"stu_{UID}"}

        self.assertEqual(session.provision_aws_database(UID)["created_at"], 1)
        self.db.create_user_secret.assert_not_called()
        self.assertEqual(self.table.puts, [])

    def test_second_request_during_creation_is_turned_away_and_changes_nothing(self):
        # The second POST arrives while the first is still creating the role. It used to write its
        # own password into the secret and the role, lose the final write, and then drop the
        # playground the first request had just reported as ACTIVE.
        outcome = {}

        def second_request_arrives(*args, **kwargs):
            try:
                session.provision_aws_database(UID)
            except lifecycle.SessionUnavailable as exc:
                outcome["second"] = exc
            return PLAYGROUND

        self.db.create_playground.side_effect = second_request_arrives
        first = session.provision_aws_database(UID)

        self.assertIsInstance(outcome.get("second"), lifecycle.SessionUnavailable)
        self.assertEqual(first["status"], "ACTIVE")
        self.assertEqual(self.table.item["status"], "ACTIVE")
        self.db.create_user_secret.assert_called_once()   # the password was written once
        self.db.create_playground.assert_called_once()
        self.db.drop_playground.assert_not_called()       # nobody rolled the winner back
        self.db.delete_user_secret.assert_not_called()

    def test_a_playground_of_the_old_design_is_removed_and_created_again(self):
        # Made before each tenant had its own database: no database_name, secret names r_<uid>.
        self.table.item = {"user_id": UID, "status": "ACTIVE", "created_at": 1, "last_active_at": 2,
                           "schema_name": f"user_{UID}", "db_role": f"r_{UID}"}
        with self.assertLogs(session.logger, "WARNING"):
            item = session.provision_aws_database(UID)

        self.db.drop_playground.assert_called_once_with(UID)
        self.db.delete_user_secret.assert_not_called()  # overwritten instead, see the docstring
        self.assertEqual(item["database_name"], f"stu_{UID}")
        self.assertEqual(self.table.puts, ["CREATING", "ACTIVE"])
        self.db.create_playground.assert_called_once()

    def test_request_that_lost_the_reservation_returns_the_playground_once_it_is_active(self):
        active = {"user_id": UID, "status": "ACTIVE", "created_at": 9990, "last_active_at": 9990}
        reads = iter([None, active])
        with patch.object(session, "get_playground_record", side_effect=lambda uid: next(reads)), \
                patch.object(session, "reserve_playground_record", return_value=False):
            self.assertEqual(session.provision_aws_database(UID), active)
        self.db.create_user_secret.assert_not_called()

    def test_reservation_left_by_a_crashed_request_is_taken_over_after_it_expires(self):
        self.table.item = {"user_id": UID, "status": "CREATING", "created_at": 9000,
                           "create_token": "dead", "create_until": 9060}

        self.assertEqual(session.provision_aws_database(UID)["status"], "ACTIVE")
        self.db.create_playground.assert_called_once()  # idempotent: resets the role password

    def test_reservation_that_has_not_expired_is_respected(self):
        self.table.item = {"user_id": UID, "status": "CREATING", "created_at": 9990,
                           "create_token": "live", "create_until": 10050}

        with self.assertRaises(lifecycle.SessionUnavailable):
            session.provision_aws_database(UID)
        self.db.create_user_secret.assert_not_called()

    def test_failed_creation_removes_what_was_made_so_the_user_can_try_again(self):
        self.db.create_playground.side_effect = RuntimeError("database down")

        with self.assertRaises(RuntimeError):
            session.provision_aws_database(UID)
        # create_playground cannot run in one transaction, so a part of the tenant may exist.
        self.db.drop_playground.assert_called_once_with(UID)
        self.db.delete_user_secret.assert_called_once_with("arn:secret")
        self.assertIsNone(self.table.item)

    def test_a_failed_rollback_still_reports_the_original_error_and_cleans_up_the_rest(self):
        self.db.create_playground.side_effect = RuntimeError("database down")
        self.db.drop_playground.side_effect = RuntimeError("drop failed too")

        with self.assertLogs(session.logger, level="ERROR"), self.assertRaisesRegex(RuntimeError, "database down"):
            session.provision_aws_database(UID)
        self.db.delete_user_secret.assert_called_once_with("arn:secret")
        self.assertIsNone(self.table.item)

    def test_the_active_record_names_the_tenant_database(self):
        item = session.provision_aws_database(UID)
        self.assertEqual((item["database_name"], item["schema_name"], item["db_role"]),
                         (f"stu_{UID}", "workspace", f"stu_{UID}"))

    def test_failure_after_the_database_step_also_drops_the_playground(self):
        with patch.object(session, "save_playground_record", side_effect=RuntimeError("DynamoDB down")):
            with self.assertRaises(RuntimeError):
                session.provision_aws_database(UID)
        self.db.drop_playground.assert_called_once_with(UID)
        self.db.delete_user_secret.assert_called_once_with("arn:secret")
        self.assertIsNone(self.table.item)

    def test_request_whose_reservation_was_taken_over_does_not_roll_back_the_new_owner(self):
        def taken_over(*args, **kwargs):
            self.table.item["create_token"] = "someone-else"
            return PLAYGROUND

        self.db.create_playground.side_effect = taken_over
        with self.assertRaises(lifecycle.SessionUnavailable):
            session.provision_aws_database(UID)
        self.db.drop_playground.assert_not_called()
        self.db.delete_user_secret.assert_not_called()
        self.assertEqual(self.table.item["create_token"], "someone-else")


class SessionResponseTests(unittest.TestCase):
    def event(self, method):
        return {"rawPath": "/session", "requestContext": {
            "http": {"method": method}, "authorizer": {"lambda": {"user_id": UID}}}}

    def test_unexpected_error_is_logged_and_not_sent_to_the_client(self):
        context = MagicMock(aws_request_id="req-123")
        secret_text = "could not connect to db.internal as postgres with arn:aws:secretsmanager:x"
        with patch.object(session, "provision_aws_database", side_effect=RuntimeError(secret_text)), \
                self.assertLogs(session.logger, level="ERROR") as logs:
            response = session.lambda_handler(self.event("POST"), context)

        self.assertEqual(response["statusCode"], 500)
        self.assertEqual(json.loads(response["body"]), {"error": "Internal error (request ID req-123)"})
        self.assertIn(secret_text, "\n".join(logs.output))

    def test_get_treats_a_playground_of_the_old_design_as_missing(self):
        old = {"user_id": UID, "status": "ACTIVE", "created_at": 1, "last_active_at": 2, "schema_name": f"user_{UID}"}
        with patch.object(session, "get_playground_record", return_value=old):
            response = session.lambda_handler(self.event("GET"), MagicMock())
        self.assertEqual(response["statusCode"], 404)

    def test_busy_playground_reaches_the_router_as_409(self):
        with patch("boto3.client"), patch("boto3.resource"):
            import app as router
        table = MagicMock()
        table.update_item.side_effect = refused()
        table.put_item.side_effect = refused()
        table.get_item.return_value = {"Item": {"user_id": UID, "status": "CREATING",
                                                "create_token": "live", "create_until": 2 ** 40}}
        context = MagicMock()
        context.get_remaining_time_in_millis.return_value = 15000
        with patch.object(lifecycle, "table", return_value=table), \
                patch.dict(os.environ, {"PLAYGROUNDS_TABLE": "t"}):
            created = router.lambda_handler(self.event("POST"), context)
            fetched = router.lambda_handler(self.event("GET"), context)
            deleted = router.lambda_handler(self.event("DELETE"), context)

        self.assertEqual(created["statusCode"], 409)
        self.assertEqual(json.loads(created["body"])["error"]["code"], "SESSION_UNAVAILABLE")
        self.assertEqual(fetched["statusCode"], 404)   # not usable yet
        self.assertEqual(deleted["statusCode"], 409)   # creation is not interrupted
        table.put_item.assert_called_once()            # only POST tried to reserve, and was refused


if __name__ == "__main__":
    unittest.main()
