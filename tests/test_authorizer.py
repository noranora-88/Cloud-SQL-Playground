import os
import time
import unittest

import jwt

from lambdas.authorizer import app
from lambdas.shared import auth_utils


class AuthorizerTests(unittest.TestCase):
    def setUp(self):
        os.environ["LOCAL"] = "1"
        auth_utils._jwt_key = None
        self.user = {
            "user_id": "0123456789ab",
            "email": "student1@test.com",
            "role": "student",
        }

    def tearDown(self):
        os.environ.pop("LOCAL", None)
        auth_utils._jwt_key = None

    def authorize(self, token=None, header_name="authorization"):
        headers = {} if token is None else {header_name: f"Bearer {token}"}
        return app.handler({"headers": headers}, None)

    def test_valid_token_returns_identity_context(self):
        token, _ = auth_utils.issue_jwt(self.user)
        result = self.authorize(token, header_name="Authorization")
        self.assertTrue(result["isAuthorized"])
        self.assertEqual(
            result["context"],
            {
                "user_id": "0123456789ab",
                "email": "student1@test.com",
                "role": "student",
            },
        )

    def test_missing_empty_and_garbage_tokens_are_rejected(self):
        self.assertEqual(self.authorize(), {"isAuthorized": False})
        self.assertEqual(
            app.handler({"headers": {"authorization": "Bearer "}}, None),
            {"isAuthorized": False},
        )
        self.assertEqual(self.authorize("abc"), {"isAuthorized": False})

    def test_expired_wrong_key_and_none_algorithm_are_rejected(self):
        expired, _ = auth_utils.issue_jwt(self.user, hours=-1)
        claims = {
            "sub": self.user["user_id"],
            "email": self.user["email"],
            "role": self.user["role"],
            "iat": int(time.time()),
            "exp": int(time.time()) + 300,
        }
        wrong_key = jwt.encode(
            claims, "wrong-key-that-is-at-least-32-bytes-long", algorithm="HS256"
        )
        none_algorithm = jwt.encode(claims, None, algorithm="none")
        for token in (expired, wrong_key, none_algorithm):
            with self.subTest(token=token):
                self.assertEqual(self.authorize(token), {"isAuthorized": False})

    def test_token_missing_required_claim_is_rejected(self):
        claims = {
            "sub": self.user["user_id"],
            "email": self.user["email"],
            "iat": int(time.time()),
            "exp": int(time.time()) + 300,
        }
        token = jwt.encode(claims, auth_utils.jwt_key(), algorithm="HS256")
        self.assertEqual(self.authorize(token), {"isAuthorized": False})

    def test_signed_token_with_non_provisioning_user_id_is_rejected(self):
        claims = {
            "sub": "67070098",
            "email": self.user["email"],
            "role": self.user["role"],
            "iat": int(time.time()),
            "exp": int(time.time()) + 300,
        }
        token = jwt.encode(claims, auth_utils.jwt_key(), algorithm="HS256")
        self.assertEqual(self.authorize(token), {"isAuthorized": False})


if __name__ == "__main__":
    unittest.main()
