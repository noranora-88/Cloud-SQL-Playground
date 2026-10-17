import json
import os
import time
import unittest

import jwt

from lambdas.shared import auth_utils
from lambdas.shared.response import err, ok


class AuthUtilsTests(unittest.TestCase):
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

    def test_hash_and_verify_password(self):
        password_hash, salt = auth_utils.hash_password("Demo#2026")
        self.assertEqual(len(salt), 32)
        self.assertTrue(auth_utils.verify_password("Demo#2026", salt, password_hash))
        self.assertFalse(auth_utils.verify_password("wrong", salt, password_hash))

    def test_issue_and_decode_jwt(self):
        token, expires_at = auth_utils.issue_jwt(self.user)
        claims = auth_utils.decode_jwt(token)
        self.assertEqual(claims["sub"], self.user["user_id"])
        self.assertEqual(claims["role"], "student")
        self.assertGreater(expires_at, int(time.time()))

    def test_user_id_must_match_provisioning_contract(self):
        for invalid_id in (None, "", "12345678", "ABCDEF123456", "g123456789ab"):
            with self.subTest(user_id=invalid_id):
                with self.assertRaises(ValueError):
                    auth_utils.validate_user_id(invalid_id)

        self.assertEqual(
            auth_utils.validate_user_id("0123456789ab"), "0123456789ab"
        )

        invalid_user = dict(self.user, user_id="12345678")
        with self.assertRaises(ValueError):
            auth_utils.issue_jwt(invalid_user)

    def test_expired_jwt_is_rejected(self):
        token, _ = auth_utils.issue_jwt(self.user, hours=-1)
        with self.assertRaises(jwt.ExpiredSignatureError):
            auth_utils.decode_jwt(token)

    def test_wrong_key_and_none_algorithm_are_rejected(self):
        claims = {
            "sub": self.user["user_id"],
            "email": self.user["email"],
            "role": self.user["role"],
            "exp": int(time.time()) + 300,
        }
        wrong_key_token = jwt.encode(
            claims, "wrong-key-that-is-at-least-32-bytes-long", algorithm="HS256"
        )
        none_token = jwt.encode(claims, None, algorithm="none")
        with self.assertRaises(jwt.InvalidTokenError):
            auth_utils.decode_jwt(wrong_key_token)
        with self.assertRaises(jwt.InvalidTokenError):
            auth_utils.decode_jwt(none_token)


class ResponseTests(unittest.TestCase):
    def test_ok(self):
        response = ok({"ready": True}, status=201)
        self.assertEqual(response["statusCode"], 201)
        self.assertEqual(json.loads(response["body"]), {"ready": True})

    def test_err(self):
        response = err(400, "BAD_REQUEST", "invalid")
        self.assertEqual(response["statusCode"], 400)
        self.assertEqual(
            json.loads(response["body"]),
            {"error": {"code": "BAD_REQUEST", "message": "invalid"}},
        )


if __name__ == "__main__":
    unittest.main()
