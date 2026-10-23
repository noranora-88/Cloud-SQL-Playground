"""Read-only admin authorization and data disclosure boundaries (offline)."""
import base64
import json
import unittest
from decimal import Decimal
from unittest.mock import MagicMock, patch

from lambdas.admin import handler as admin


class AdminTests(unittest.TestCase):
    def setUp(self):
        self.users = MagicMock()
        self.playgrounds = MagicMock()
        self.identity = {"sub": "0123456789ab", "email": "admin@test.com", "role": "admin"}
        self.users.get_item.return_value = {"Item": {"user_id": self.identity["sub"], "role": "admin"}}
        self.users.scan.return_value = {"Items": []}
        self.playgrounds.scan.return_value = {"Items": []}
        self.tables = patch.object(admin, "tables", return_value=(self.users, self.playgrounds)).start()
        self.decode = patch.object(admin, "decode_jwt", return_value=self.identity).start()
        self.addCleanup(patch.stopall)

    def invoke(self, path="/admin/users", params=None, token="valid", method="GET", body=None):
        return admin.handler({"rawPath": path, "requestContext": {"http": {"method": method}}, "body": body,
                              "headers": {"authorization": f"Bearer {token}"} if token else {},
                              "queryStringParameters": params}, None)

    def test_missing_or_invalid_token_never_reads_tables(self):
        self.assertEqual(self.invoke(token=None)["statusCode"], 401)
        self.decode.side_effect = ValueError("bad signature")
        self.assertEqual(self.invoke()["statusCode"], 401)
        self.tables.assert_not_called()

    def test_role_is_checked_fresh_not_from_jwt(self):
        self.users.get_item.return_value = {"Item": {"user_id": self.identity["sub"], "role": "student"}}
        self.assertEqual(self.invoke()["statusCode"], 403)
        self.users.scan.assert_not_called()
        self.users.get_item.assert_called_once_with(Key={"email": "admin@test.com"}, ConsistentRead=True)

    def test_missing_disabled_and_mismatched_accounts_denied(self):
        for account in [None, {"role": "admin", "user_id": "abcdef012345"},
                        {"role": "admin", "user_id": self.identity["sub"], "enabled": False},
                        {"role": "admin", "user_id": self.identity["sub"], "status": "DISABLED"}]:
            self.users.get_item.return_value = {"Item": account}
            self.assertEqual(self.invoke()["statusCode"], 403)

    def test_users_only_return_public_fields_and_cursor(self):
        self.users.scan.return_value = {"Items": [{"email": "a@test.com", "user_id": "abcdef012345",
            "role": "student", "password_hash": "PRIVATE", "salt": "PRIVATE", "created_at": Decimal(10)}],
            "LastEvaluatedKey": {"email": "a@test.com"}}
        res = self.invoke()
        self.assertEqual(res["statusCode"], 200)
        self.assertNotIn("PRIVATE", res["body"])
        data = json.loads(res["body"])
        self.assertEqual(data["items"][0]["created_at"], 10)
        self.invoke(params={"cursor": data["next_cursor"], "limit": "10"})
        self.assertEqual(self.users.scan.call_args.kwargs["ExclusiveStartKey"], {"email": "a@test.com"})
        self.assertEqual(self.users.scan.call_args.kwargs["Limit"], 10)

    def test_playgrounds_exclude_share_records_and_credentials(self):
        self.playgrounds.scan.return_value = {"Items": [
            {"user_id": "share#abc", "sql": "private query"},
            {"user_id": "0123456789ab", "status": "ACTIVE", "database_name": "stu_0123456789ab",
             "schema_name": "workspace", "db_role": "stu_0123456789ab",
             "secret_name": "PRIVATE", "query_history": ["PRIVATE"], "lease_token": "PRIVATE"}]}
        res = self.invoke("/admin/playgrounds")
        data = json.loads(res["body"])
        self.assertEqual(len(data["items"]), 1)
        self.assertEqual(data["items"][0]["database_name"], "stu_0123456789ab")
        self.assertNotIn("PRIVATE", res["body"])
        self.assertNotIn("private query", res["body"])

    def test_bad_pagination_is_400(self):
        for params in [{"limit": "0"}, {"limit": "101"}, {"limit": "foo"}, {"cursor": "!"},
                       {"cursor": base64.urlsafe_b64encode(b'{"user_id":"abc"}').decode()}]:
            self.assertEqual(self.invoke(params=params)["statusCode"], 400)
        self.users.scan.assert_not_called()

    def test_database_failure_is_sanitized_and_fails_closed(self):
        self.users.get_item.side_effect = RuntimeError("PRIVATE")
        res = self.invoke()
        self.assertEqual(res["statusCode"], 500)
        self.assertNotIn("PRIVATE", res["body"])
        self.users.scan.assert_not_called()

    def test_authorizer_context_cannot_replace_signed_token(self):
        res = admin.handler({"rawPath": "/admin/users", "requestContext": {
            "http": {"method": "GET"}, "authorizer": {"lambda": self.identity}}}, None)
        self.assertEqual(res["statusCode"], 401)

    def test_real_jwt_signature_is_required(self):
        from lambdas.shared import auth_utils
        import jwt
        import time
        # Bypass the decoder mock for this case, keeping all DynamoDB calls offline.
        with patch.object(admin, "decode_jwt", side_effect=auth_utils.decode_jwt), patch.object(auth_utils, "_jwt_key", "x" * 32):
            claims = {**self.identity, "iat": int(time.time()), "exp": int(time.time()) + 60}
            self.assertEqual(self.invoke(token=jwt.encode(claims, "x" * 32, algorithm="HS256"))["statusCode"], 200)
            self.assertEqual(self.invoke(token=jwt.encode(claims, "y" * 32, algorithm="HS256"))["statusCode"], 401)

    def test_router_dispatches_admin_without_session_or_database(self):
        import app as router
        with patch.object(router, "admin_handler", return_value={"statusCode": 403}) as handler:
            event = {"rawPath": "/admin/users", "requestContext": {"http": {"method": "GET"}}}
            self.assertEqual(router.lambda_handler(event, None)["statusCode"], 403)
            handler.assert_called_once_with(event, None)

    def test_create_student_hashes_password_and_uses_conditional_insert(self):
        from lambdas.shared.auth_utils import verify_password, validate_user_id
        response = self.invoke(method="POST", body=json.dumps({"email": " NEW@Example.com ", "password": "Strong#2026"}))
        self.assertEqual(response["statusCode"], 201)
        item = self.users.put_item.call_args.kwargs["Item"]
        self.assertEqual(item["email"], "new@example.com")
        self.assertEqual(item["role"], "student")
        validate_user_id(item["user_id"])
        self.assertTrue(verify_password("Strong#2026", item["salt"], item["password_hash"]))
        self.assertEqual(self.users.put_item.call_args.kwargs["ConditionExpression"], "attribute_not_exists(email)")
        for secret in ["Strong#2026", item["password_hash"], item["salt"]]:
            self.assertNotIn(secret, response["body"])

    def test_create_rejects_bad_body_and_admin_role_injection(self):
        for body in ['[]', '{', '{}', json.dumps({"email": "bad", "password": "Strong#2026"}),
                     json.dumps({"email": "n@e.com", "password": "short"}),
                     json.dumps({"email": "n@e.com", "password": "x" * 129}),
                     json.dumps({"email": "n@e.com", "password": "Strong#2026", "role": "admin"}),
                     json.dumps({"email": ["n@e.com"], "password": "Strong#2026"})]:
            self.assertEqual(self.invoke(method="POST", body=body)["statusCode"], 400)
        self.users.put_item.assert_not_called()

    def test_duplicate_email_returns_conflict_without_overwriting(self):
        from botocore.exceptions import ClientError
        self.users.put_item.side_effect = ClientError({"Error": {"Code": "ConditionalCheckFailedException", "Message": "exists"}}, "PutItem")
        self.assertEqual(self.invoke(method="POST", body=json.dumps({"email": "n@e.com", "password": "Strong#2026"}))["statusCode"], 409)

    def test_student_cannot_create_users(self):
        self.users.get_item.return_value = {"Item": {"user_id": self.identity["sub"], "role": "student"}}
        self.assertEqual(self.invoke(method="POST", body=json.dumps({"email": "n@e.com", "password": "Strong#2026"}))["statusCode"], 403)
        self.users.put_item.assert_not_called()

    def test_new_account_can_login_with_original_password(self):
        from lambdas.login import app as login
        from lambdas.shared import auth_utils
        response = self.invoke(method="POST", body=json.dumps({"email": "new@example.com", "password": "Strong#2026"}))
        self.assertEqual(response["statusCode"], 201)
        account = self.users.put_item.call_args.kwargs["Item"]
        self.users.get_item.return_value = {"Item": account}
        with patch.object(login, "_table", self.users), patch.object(auth_utils, "_jwt_key", "x" * 32):
            event = {"body": json.dumps({"email": "new@example.com", "password": "Strong#2026"})}
            logged_in = login.handler(event, None)
            self.assertEqual(logged_in["statusCode"], 200)
            claims = auth_utils.decode_jwt(json.loads(logged_in["body"])["token"])
            self.assertEqual(claims["role"], "student")
            self.assertEqual(claims["sub"], account["user_id"])

    def test_write_failure_is_sanitized(self):
        self.users.put_item.side_effect = RuntimeError("private database error")
        with self.assertLogs(admin.logger, level="ERROR"):
            response = self.invoke(method="POST", body=json.dumps({"email": "n@e.com", "password": "Strong#2026"}))
        self.assertEqual(response["statusCode"], 500)
        self.assertNotIn("Strong#2026", response["body"])
        self.assertNotIn("private", response["body"])


if __name__ == "__main__":
    unittest.main()
