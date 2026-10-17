import json
import os
import unittest
from unittest.mock import patch

from lambdas.login import app
from lambdas.shared import auth_utils


class FakeTable:
    def __init__(self, users):
        self.users = users
        self.last_key = None

    def get_item(self, Key):
        self.last_key = Key
        user = self.users.get(Key["email"])
        return {"Item": user} if user else {}


class LoginHandlerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        password_hash, salt = auth_utils.hash_password("Demo#2026")
        cls.user = {
            "email": "student1@test.com",
            "user_id": "0123456789ab",
            "password_hash": password_hash,
            "salt": salt,
            "role": "student",
        }

    def setUp(self):
        os.environ["LOCAL"] = "1"
        auth_utils._jwt_key = None
        self.table = FakeTable({self.user["email"]: self.user})
        app._table = self.table

    def tearDown(self):
        os.environ.pop("LOCAL", None)
        os.environ.pop("USERS_TABLE", None)
        auth_utils._jwt_key = None
        app._table = None

    def invoke(self, body):
        event = {"body": body if isinstance(body, str) else json.dumps(body)}
        return app.handler(event, None)

    def test_valid_login_normalizes_email_and_returns_token(self):
        response = self.invoke(
            {"email": "  STUDENT1@TEST.COM ", "password": "Demo#2026"}
        )
        payload = json.loads(response["body"])
        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(self.table.last_key, {"email": "student1@test.com"})
        self.assertEqual(payload["role"], "student")
        self.assertEqual(payload["user_id"], "0123456789ab")
        self.assertEqual(auth_utils.decode_jwt(payload["token"])["sub"], "0123456789ab")

    def test_missing_or_invalid_fields_return_bad_request(self):
        for body in ({}, {"email": "x"}, {"email": "", "password": "x"}, "{"):
            with self.subTest(body=body):
                response = self.invoke(body)
                self.assertEqual(response["statusCode"], 400)

    def test_wrong_password_and_unknown_email_have_same_response(self):
        wrong_password = self.invoke(
            {"email": "student1@test.com", "password": "wrong"}
        )
        unknown_email = self.invoke(
            {"email": "unknown@test.com", "password": "Demo#2026"}
        )
        self.assertEqual(wrong_password["statusCode"], 401)
        self.assertEqual(unknown_email["statusCode"], 401)
        self.assertEqual(wrong_password["body"], unknown_email["body"])

    @patch("lambdas.login.app.boto3.resource")
    def test_users_table_uses_environment_name(self, resource):
        app._table = None
        os.environ["USERS_TABLE"] = "custom-users-table"
        app.users_table()
        resource.return_value.Table.assert_called_once_with("custom-users-table")

    @patch("lambdas.login.app.boto3.resource")
    def test_users_table_requires_environment_name(self, resource):
        app._table = None
        os.environ.pop("USERS_TABLE", None)
        with self.assertRaises(KeyError):
            app.users_table()
        resource.assert_not_called()

    def test_options_preflight_returns_ok_without_body(self):
        for event in (
            {"httpMethod": "OPTIONS"},
            {"requestContext": {"http": {"method": "OPTIONS"}}},
        ):
            with self.subTest(event=event):
                response = app.handler(event, None)
                self.assertEqual(response["statusCode"], 200)
                self.assertEqual(json.loads(response["body"]), {})


if __name__ == "__main__":
    unittest.main()
