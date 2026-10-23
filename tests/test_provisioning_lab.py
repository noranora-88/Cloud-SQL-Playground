"""Local guard checks for the direct-invoke provisioning Lab handler."""

import json
import unittest
from unittest.mock import Mock, patch

from lab import provisioning_lab as lab_test


TEST_USER_ID = "f00d00000001"


def payload(result):
    return json.loads(result["body"])


class ProvisioningLabTests(unittest.TestCase):
    def test_rejects_non_lab_id_before_any_aws_call(self):
        with patch.object(lab_test, "get_playground_record") as get_record, patch.object(
            lab_test.db, "drop_playground"
        ) as drop_playground:
            result = lab_test.lambda_handler(
                {"action": "create", "user_id": "a11111111111"}, None
            )

        self.assertEqual(result["statusCode"], 400)
        self.assertIn("dedicated f00d", payload(result)["error"])
        get_record.assert_not_called()
        drop_playground.assert_not_called()

    def test_cleanup_requires_exact_confirmation_before_any_aws_call(self):
        with patch.object(lab_test.db, "drop_playground") as drop_playground, patch.object(
            lab_test.db, "delete_user_secret"
        ) as delete_secret, patch.object(lab_test.boto3, "resource") as resource:
            result = lab_test.lambda_handler(
                {"action": "cleanup", "user_id": TEST_USER_ID, "confirm": "DELETE other"},
                None,
            )

        self.assertEqual(result["statusCode"], 400)
        drop_playground.assert_not_called()
        delete_secret.assert_not_called()
        resource.assert_not_called()

    def test_verify_rejects_wrong_role_schema_or_database_and_closes_connection(self):
        tenant = f"stu_{TEST_USER_ID}"
        cases = (
            ("stu_a11111111111", "workspace", tenant),
            (tenant, "public", tenant),
            (tenant, "workspace", "stu_a11111111111"),
        )
        for role, schema, database in cases:
            with self.subTest(role=role, schema=schema, database=database), patch.dict(
                lab_test.os.environ,
                {"DB_HOST": "localhost", "DB_SECRET_NAME": "test", "PLAYGROUNDS_TABLE": "test"},
            ), patch.object(
                lab_test, "get_playground_record", return_value={"status": "ACTIVE"}
            ), patch.object(lab_test.db, "user_conn") as user_conn:
                conn = Mock()
                conn.run.return_value = [(role, schema, "10s", database)]
                user_conn.return_value = conn

                result = lab_test.lambda_handler(
                    {"action": "verify", "user_id": TEST_USER_ID}, None
                )

                self.assertEqual(result["statusCode"], 409)
                self.assertEqual(payload(result)["error"], "playground identity mismatch")
                user_conn.assert_called_once_with(TEST_USER_ID)
                conn.close.assert_called_once_with()


    def test_verify_accepts_the_tenant_in_its_own_database(self):
        tenant = f"stu_{TEST_USER_ID}"
        with patch.dict(lab_test.os.environ,
                        {"DB_HOST": "localhost", "DB_SECRET_NAME": "test", "PLAYGROUNDS_TABLE": "test"}),                 patch.object(lab_test, "get_playground_record", return_value={"status": "ACTIVE"}),                 patch.object(lab_test.db, "user_conn") as user_conn:
            conn = Mock()
            conn.run.return_value = [(tenant, "workspace", "10s", tenant)]
            user_conn.return_value = conn
            result = lab_test.lambda_handler({"action": "verify", "user_id": TEST_USER_ID}, None)
        self.assertEqual(result["statusCode"], 200)
        self.assertEqual(payload(result)["database_name"], tenant)


if __name__ == "__main__":
    unittest.main()
