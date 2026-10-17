"""Offline lifecycle checks; no AWS credentials or database required."""

import os
import json
import unittest
from unittest.mock import MagicMock, patch

from botocore.exceptions import ClientError
from lambdas.cleanup import app as cleanup
from lambdas.shared import lifecycle

UID = "a11111111111"


def error(code):
    return ClientError({"Error": {"Code": code, "Message": "test"}}, "UpdateItem")


class CleanupTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"IDLE_MINUTES": "30", "DRY_RUN": "false"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.clock = patch("time.time", return_value=10000)
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.table = MagicMock()
        self.table.meta.client.describe_time_to_live.return_value = {
            "TimeToLiveDescription": {"TimeToLiveStatus": "DISABLED"}}
        self.table.scan.return_value = {"Items": [{"user_id": UID, "status": "ACTIVE", "last_active_at": 1}]}
        self.context = MagicMock()
        self.context.get_remaining_time_in_millis.return_value = 60000

    def run_cleanup(self):
        with patch.object(lifecycle, "table", return_value=self.table):
            return cleanup.handler({}, self.context)

    @patch.object(lifecycle, "purge_resources")
    def test_all_pages_and_delete_metadata_last(self, purge):
        self.table.scan.side_effect = [
            {"Items": [], "LastEvaluatedKey": {"user_id": "000000000000"}},
            {"Items": [{"user_id": UID, "status": "ACTIVE"}]}]
        purge.side_effect = lambda uid: self.table.delete_item.assert_not_called()
        result = self.run_cleanup()
        self.assertEqual(result["deleted"], [UID])
        self.assertEqual(self.table.scan.call_args.kwargs["ExclusiveStartKey"], {"user_id": "000000000000"})
        condition = self.table.update_item.call_args.kwargs["ConditionExpression"]
        self.assertIn("last_active_at < :cutoff", condition)
        self.assertIn("lease_until < :now", condition)
        self.assertIn("lease_token = :token", self.table.delete_item.call_args.kwargs["ConditionExpression"])

    @patch.object(lifecycle, "purge_resources")
    def test_activity_wins_race_with_cleanup(self, purge):
        self.table.update_item.side_effect = error("ConditionalCheckFailedException")
        self.assertEqual(self.run_cleanup()["skipped"], [UID])
        purge.assert_not_called()
        self.table.delete_item.assert_not_called()

    @patch.object(lifecycle, "purge_resources")
    def test_busy_session_and_dry_run_never_delete(self, purge):
        self.table.scan.return_value = {"Items": [{"user_id": UID, "lease_until": 10100}]}
        self.assertEqual(self.run_cleanup()["skipped"], [UID])
        self.table.scan.return_value = {"Items": [{"user_id": UID}]}
        with patch.dict(os.environ, {"DRY_RUN": "true"}):
            self.assertEqual(self.run_cleanup()["candidates"], [UID])
        self.table.update_item.assert_not_called()
        purge.assert_not_called()

    @patch.object(lifecycle, "purge_resources", side_effect=RuntimeError("DB unavailable"))
    def test_failure_keeps_retry_record_and_fails_invocation(self, purge):
        with self.assertLogs(cleanup.logger, level="INFO"), self.assertRaises(RuntimeError):
            self.run_cleanup()
        self.table.delete_item.assert_not_called()
        self.assertEqual(self.table.update_item.call_count, 1)

    @patch.object(lifecycle, "purge_resources")
    def test_deleting_record_is_retried(self, purge):
        self.table.scan.return_value = {"Items": [{"user_id": UID, "status": "DELETING", "lease_until": 9900}]}
        self.assertEqual(self.run_cleanup()["deleted"], [UID])

    def test_ttl_and_http_event_rejected_before_mutation(self):
        self.table.meta.client.describe_time_to_live.return_value = {
            "TimeToLiveDescription": {"TimeToLiveStatus": "ENABLED"}}
        with self.assertRaises(RuntimeError):
            self.run_cleanup()
        with self.assertRaises(ValueError):
            cleanup.handler({"rawPath": "/cleanup"}, self.context)
        self.table.scan.assert_not_called()

    @patch.object(lifecycle, "purge_resources")
    def test_near_timeout_defers_remaining_work(self, purge):
        self.context.get_remaining_time_in_millis.return_value = 15000
        self.assertTrue(self.run_cleanup()["deferred"])
        purge.assert_not_called()

    def test_router_lease_blocks_cleanup_and_releases_on_error(self):
        with patch.object(lifecycle, "table", return_value=self.table):
            with self.assertRaises(RuntimeError):
                with lifecycle.session_lease(UID, 90, touch=True):
                    acquire = self.table.update_item.call_args.kwargs
                    self.assertEqual(acquire["ExpressionAttributeValues"][":until"], 10090)
                    self.assertIn("last_active_at = :now", acquire["UpdateExpression"])
                    raise RuntimeError("handler failure")
        release = self.table.update_item.call_args.kwargs
        self.assertIn("lease_token = :token", release["ConditionExpression"])
        self.assertIn("REMOVE lease_token, lease_until", release["UpdateExpression"])

    def test_deleting_session_cannot_be_used_or_recreated(self):
        self.table.update_item.side_effect = error("ConditionalCheckFailedException")
        self.table.get_item.return_value = {"Item": {"status": "DELETING"}}
        with patch.object(lifecycle, "table", return_value=self.table):
            with self.assertRaises(lifecycle.SessionUnavailable):
                with lifecycle.session_lease(UID, 90, allow_missing=True):
                    self.fail("must not enter handler")
            self.table.get_item.return_value = {}
            with lifecycle.session_lease(UID, 90, allow_missing=True):
                pass  # Successfully purged sessions can be created again.

    def test_playground_that_is_being_created_is_left_to_the_session_handler(self):
        self.table.update_item.side_effect = error("ConditionalCheckFailedException")
        self.table.get_item.return_value = {"Item": {"status": "CREATING"}}
        with patch.object(lifecycle, "table", return_value=self.table):
            with lifecycle.session_lease(UID, 90, allow_missing=True):
                pass  # POST and GET /session: the handler answers from the record
            with self.assertRaises(lifecycle.SessionUnavailable) as busy:
                with lifecycle.session_lease(UID, 90):
                    self.fail("queries must wait until the playground is ACTIVE")
            self.assertIs(type(busy.exception), lifecycle.SessionUnavailable)  # 409, not the 404 of SessionMissing

    @patch.object(lifecycle, "purge_resources")
    def test_creating_record_left_by_a_dead_request_is_removed_after_its_reservation_ends(self, purge):
        self.table.scan.return_value = {"Items": [{"user_id": UID, "status": "CREATING", "create_until": 9000}]}
        self.assertEqual(self.run_cleanup()["deleted"], [UID])

        purge.assert_called_once_with(UID)  # drops what the dead request had created, then the secret
        claim = self.table.update_item.call_args.kwargs
        # A reservation that is still running fails this condition, as does one a new POST took over.
        self.assertIn("(#s = :creating AND create_until < :now)", claim["ConditionExpression"])
        self.assertEqual(claim["ExpressionAttributeValues"][":now"], 10000)
        self.assertEqual(claim["ExpressionAttributeValues"][":creating"], "CREATING")

    def test_db_failure_preserves_secret_and_missing_secret_is_idempotent(self):
        with patch.object(lifecycle.db, "drop_playground", side_effect=RuntimeError), \
                patch.object(lifecycle.db, "delete_user_secret") as delete:
            with self.assertRaises(RuntimeError):
                lifecycle.purge_resources(UID)
            delete.assert_not_called()
        with patch.object(lifecycle.db, "drop_playground"), \
                patch.object(lifecycle.db, "delete_user_secret", side_effect=error("ResourceNotFoundException")):
            lifecycle.purge_resources(UID)

    def test_router_uses_lease_and_rejects_busy_session(self):
        with patch("boto3.client"), patch("boto3.resource"):
            import app as router
        event = {"rawPath": "/api/query/execute", "requestContext": {
            "http": {"method": "POST"}, "authorizer": {"lambda": {"user_id": UID}}}}
        with patch.object(lifecycle, "table", return_value=self.table), \
                patch.object(router, "query_handler", return_value={"statusCode": 200}) as query:
            self.assertEqual(router.lambda_handler(event, self.context)["statusCode"], 200)
            query.assert_called_once()
            self.table.update_item.side_effect = error("ConditionalCheckFailedException")
            self.table.get_item.return_value = {"Item": {"status": "DELETING"}}
            self.assertEqual(router.lambda_handler(event, self.context)["statusCode"], 409)
            query.assert_called_once()

    def test_router_answers_404_not_busy_when_the_user_has_no_playground(self):
        with patch("boto3.client"), patch("boto3.resource"):
            import app as router
        self.table.update_item.side_effect = error("ConditionalCheckFailedException")
        self.table.get_item.return_value = {}
        for path, method in (("/api/query/execute", "POST"), ("/datasets/import", "POST"),
                             ("/api/schema/metadata", "GET"), ("/session", "DELETE")):
            event = {"rawPath": path, "requestContext": {
                "http": {"method": method}, "authorizer": {"lambda": {"user_id": UID}}}}
            with self.subTest(path=path, method=method), \
                    patch.object(lifecycle, "table", return_value=self.table), \
                    patch.object(router, "route_request") as route:
                response = router.lambda_handler(event, self.context)
                self.assertEqual(response["statusCode"], 404)
                # Same body as GET /session, which the web client already treats as "create one first".
                self.assertEqual(json.loads(response["body"]), {"error": "No active playground found"})
                route.assert_not_called()

    def test_get_missing_session_reaches_404_handler(self):
        with patch("boto3.client"), patch("boto3.resource"):
            import app as router
        event = {"rawPath": "/session", "requestContext": {
            "http": {"method": "GET"}, "authorizer": {"lambda": {"user_id": UID}}}}
        self.table.update_item.side_effect = error("ConditionalCheckFailedException")
        self.table.get_item.return_value = {}
        with patch.object(lifecycle, "table", return_value=self.table), \
                patch.object(router, "session_handler", return_value={"statusCode": 404}) as session:
            self.assertEqual(router.lambda_handler(event, self.context)["statusCode"], 404)
            session.assert_called_once_with(event, self.context)

    def test_warning_time_and_capture_artifacts(self):
        from lambdas.session.lambda_function import playground_view
        from infra.capture_ops import widgets, log_svg
        from infra.package_person5 import package_sources
        from pathlib import Path
        view = playground_view({"user_id": UID, "last_active_at": 10000})
        self.assertEqual(view["warning_at"], 11500)
        self.assertEqual(view["expires_at"], 11800)
        self.assertEqual(len(widgets("router", "cleanup", "rds", "us-east-1")), 2)
        self.assertIn("NOT verified", log_svg([], "123", "now"))
        self.assertIn("&lt;", log_svg([{"timestamp": 0, "message": "<log>"}], "123", "now"))
        sources = package_sources(Path(__file__).resolve().parents[1])
        self.assertTrue(any(p.as_posix().endswith("lambdas/cleanup/app.py") for p in sources))
        # db.connect reads this file when DB_SSL_CA_FILE is set; without it in the package every connection fails
        self.assertTrue(any(p.as_posix().endswith("lambdas/shared/rds-us-east-1-bundle.pem") for p in sources))
        self.assertFalse(any(p.name.startswith("test_") or "lab" in p.parts for p in sources))


if __name__ == "__main__":
    unittest.main()
