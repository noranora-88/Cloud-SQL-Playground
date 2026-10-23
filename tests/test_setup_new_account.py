"""Unit tests for scripts/setup_new_account.py (offline, no live AWS needed)."""

import json
import unittest
from unittest.mock import MagicMock, patch

from botocore.exceptions import ClientError

from scripts import setup_new_account


class TestSetupNewAccount(unittest.TestCase):
    def test_generate_secure_password(self):
        pwd1 = setup_new_account.generate_secure_password(24)
        pwd2 = setup_new_account.generate_secure_password(24)
        self.assertEqual(len(pwd1), 24)
        self.assertEqual(len(pwd2), 24)
        self.assertNotEqual(pwd1, pwd2)
        # Ensure character classes are present
        self.assertTrue(any(c.islower() for c in pwd1))
        self.assertTrue(any(c.isupper() for c in pwd1))
        self.assertTrue(any(c.isdigit() for c in pwd1))
        self.assertTrue(any(c in "!#$%^&*()-_=+" for c in pwd1))

    def test_setup_secrets_manager_preserves_existing(self):
        mock_session = MagicMock()
        mock_sm = MagicMock()
        mock_session.client.return_value = mock_sm
        # describe_secret succeeds -> already exists
        mock_sm.describe_secret.return_value = {"Name": "jwt-secret"}

        res = setup_new_account.setup_secrets_manager(mock_session)
        self.assertEqual(res, "jwt-secret")
        mock_sm.create_secret.assert_not_called()

    def test_setup_secrets_manager_creates_when_missing(self):
        mock_session = MagicMock()
        mock_sm = MagicMock()
        mock_session.client.return_value = mock_sm
        mock_sm.describe_secret.side_effect = ClientError(
            {"Error": {"Code": "ResourceNotFoundException", "Message": "Not found"}},
            "describe_secret"
        )

        res = setup_new_account.setup_secrets_manager(mock_session)
        self.assertEqual(res, "jwt-secret")
        mock_sm.create_secret.assert_called_once()
        call_kwargs = mock_sm.create_secret.call_args[1]
        self.assertEqual(call_kwargs["Name"], "jwt-secret")
        secret_payload = json.loads(call_kwargs["SecretString"])
        self.assertTrue(bool(secret_payload.get("secret")))

    def test_setup_rds_preserves_existing_credentials(self):
        mock_session = MagicMock()
        mock_rds = MagicMock()
        mock_sm = MagicMock()
        mock_session.client.side_effect = lambda service: mock_rds if service == "rds" else mock_sm

        # Subnet group exists
        mock_rds.describe_db_subnet_groups.return_value = {}
        # Existing secret has password
        mock_sm.get_secret_value.return_value = {
            "SecretString": json.dumps({"username": "postgres", "password": "Existing#Password123!"})
        }
        # Instance exists with active endpoint
        mock_rds.describe_db_instances.return_value = {
            "DBInstances": [{
                "DBInstanceIdentifier": "sqlpg-postgres",
                "DBInstanceStatus": "available",
                "Endpoint": {"Address": "sqlpg.real-host.com"}
            }]
        }

        vpc_outputs = {
            "PrivateSubnetA": "sub-a",
            "PrivateSubnetB": "sub-b",
            "AuroraSecurityGroupId": "sg-aurora"
        }
        endpoint, secret_name = setup_new_account.setup_rds_postgresql(mock_session, vpc_outputs, skip_wait=False)

        self.assertEqual(endpoint, "sqlpg.real-host.com")
        self.assertEqual(secret_name, "sqlpg/master-credentials")
        # Ensure existing password was preserved in synchronized secret
        put_kwargs = mock_sm.put_secret_value.call_args[1]
        synced_creds = json.loads(put_kwargs["SecretString"])
        self.assertEqual(synced_creds["password"], "Existing#Password123!")
        self.assertEqual(synced_creds["host"], "sqlpg.real-host.com")
        mock_rds.create_db_instance.assert_not_called()

    def test_setup_rds_skip_wait_halts_on_missing_endpoint(self):
        mock_session = MagicMock()
        mock_rds = MagicMock()
        mock_sm = MagicMock()
        mock_session.client.side_effect = lambda service: mock_rds if service == "rds" else mock_sm

        mock_rds.describe_db_subnet_groups.return_value = {}
        mock_sm.get_secret_value.side_effect = ClientError(
            {"Error": {"Code": "ResourceNotFoundException", "Message": "Not found"}},
            "get_secret_value"
        )
        # No instance yet: the script creates it and must not wait for an endpoint
        mock_rds.describe_db_instances.side_effect = ClientError(
            {"Error": {"Code": "DBInstanceNotFound", "Message": "Not found"}},
            "describe_db_instances"
        )

        vpc_outputs = {"PrivateSubnetA": "sub-a", "PrivateSubnetB": "sub-b", "AuroraSecurityGroupId": "sg-aurora"}
        endpoint, secret_name = setup_new_account.setup_rds_postgresql(mock_session, vpc_outputs, skip_wait=True)

        # Must return None for endpoint and NEVER use a hardcoded dummy host
        self.assertIsNone(endpoint)
        self.assertEqual(secret_name, "sqlpg/master-credentials")
        mock_rds.create_db_instance.assert_called_once()
        mock_rds.get_waiter.assert_not_called()

    def test_vpc_core_template_contains_secrets_manager_endpoint(self):
        template_text = setup_new_account.CFN_VPC_TEMPLATE.read_text(encoding="utf-8")
        self.assertIn("SecretsManagerEndpoint:", template_text)
        self.assertIn("com.amazonaws.${AWS::Region}.secretsmanager", template_text)
        self.assertIn("PrivateDnsEnabled: true", template_text)
        self.assertIn("SecretsManagerEndpointId:", template_text)
        # Port 443 ingress for interface endpoints
        self.assertIn("FromPort: 443", template_text)
        self.assertIn("ToPort: 443", template_text)

    def test_api_gateway_routes_coverage(self):
        # Public routes
        self.assertIn("GET /health", setup_new_account.PUBLIC_ROUTES)
        self.assertIn("POST /auth/login", setup_new_account.PUBLIC_ROUTES)
        self.assertIn("GET /api/playground/share", setup_new_account.PUBLIC_ROUTES)
        self.assertIn("POST /upload-url", setup_new_account.PUBLIC_ROUTES)

        # Protected routes
        self.assertIn("POST /auth/renew", setup_new_account.PROTECTED_ROUTES)
        self.assertNotIn("POST /auth/renew", setup_new_account.PUBLIC_ROUTES)
        self.assertIn("GET /session", setup_new_account.PROTECTED_ROUTES)
        self.assertIn("POST /session", setup_new_account.PROTECTED_ROUTES)
        self.assertIn("DELETE /session", setup_new_account.PROTECTED_ROUTES)
        self.assertIn("GET /datasets", setup_new_account.PROTECTED_ROUTES)
        self.assertIn("POST /datasets/import", setup_new_account.PROTECTED_ROUTES)
        self.assertIn("POST /api/dataset/reset", setup_new_account.PROTECTED_ROUTES)
        self.assertIn("GET /api/schema/metadata", setup_new_account.PROTECTED_ROUTES)
        self.assertIn("POST /api/query/execute", setup_new_account.PROTECTED_ROUTES)
        self.assertIn("GET /api/query/history", setup_new_account.PROTECTED_ROUTES)
        self.assertIn("GET /history", setup_new_account.PROTECTED_ROUTES)

    def test_datasets_are_uploaded_under_the_versioned_prefix_the_handler_reads(self):
        session = MagicMock()
        s3 = session.client.return_value

        bucket = setup_new_account.setup_s3_bucket(session, "123", "us-east-1")

        keys = [call.args[2] for call in s3.upload_file.call_args_list]
        self.assertEqual(bucket, "sqlpg-data-2026-123")
        self.assertEqual(len(keys), 14)
        self.assertIn("datasets/v2/company/employees.csv", keys)
        self.assertIn("datasets/v2/school/students.csv", keys)
        self.assertTrue(all(key.startswith("datasets/v2/") for key in keys))
        self.assertTrue(all(call.args[1] == bucket for call in s3.upload_file.call_args_list))


def client_error(code, operation):
    return ClientError({"Error": {"Code": code, "Message": "x"}}, operation)


class FakeAws:
    """Stateful fakes for Secrets Manager and RDS so two script runs can be compared."""

    def __init__(self):
        self.secrets = {}
        self.instance = None
        self.created_with_password = None
        self.sm = MagicMock()
        self.rds = MagicMock()
        self.session = MagicMock()
        self.session.client.side_effect = lambda name: self.rds if name == "rds" else self.sm

        def get_secret_value(SecretId):
            if SecretId not in self.secrets:
                raise client_error("ResourceNotFoundException", "get_secret_value")
            return {"SecretString": self.secrets[SecretId]}

        def describe_secret(SecretId):
            if SecretId not in self.secrets:
                raise client_error("ResourceNotFoundException", "describe_secret")
            return {"Name": SecretId}

        def create_secret(Name, SecretString, **kwargs):
            self.secrets[Name] = SecretString

        def put_secret_value(SecretId, SecretString):
            self.secrets[SecretId] = SecretString

        self.sm.get_secret_value.side_effect = get_secret_value
        self.sm.describe_secret.side_effect = describe_secret
        self.sm.create_secret.side_effect = create_secret
        self.sm.put_secret_value.side_effect = put_secret_value

        def describe_db_instances(DBInstanceIdentifier):
            if self.instance is None:
                raise client_error("DBInstanceNotFound", "describe_db_instances")
            return {"DBInstances": [self.instance]}

        def create_db_instance(**kwargs):
            self.created_with_password = kwargs["MasterUserPassword"]
            self.instance = {"DBInstanceStatus": "creating", "Endpoint": None}

        self.rds.describe_db_subnet_groups.return_value = {}
        self.rds.describe_db_instances.side_effect = describe_db_instances
        self.rds.create_db_instance.side_effect = create_db_instance

    def secret_password(self):
        return json.loads(self.secrets["sqlpg/master-credentials"]).get("password")


VPC = {"PrivateSubnetA": "sub-a", "PrivateSubnetB": "sub-b", "AuroraSecurityGroupId": "sg-db"}


class TestRdsPasswordConsistency(unittest.TestCase):
    def test_rerun_after_skip_wait_keeps_the_password_rds_was_created_with(self):
        aws = FakeAws()
        endpoint, _ = setup_new_account.setup_rds_postgresql(aws.session, VPC, skip_wait=True)
        self.assertIsNone(endpoint)
        self.assertEqual(aws.secret_password(), aws.created_with_password)

        aws.instance = {"DBInstanceStatus": "available", "Endpoint": {"Address": "db.example"}}
        endpoint, _ = setup_new_account.setup_rds_postgresql(aws.session, VPC)

        self.assertEqual(endpoint, "db.example")
        self.assertEqual(aws.secret_password(), aws.created_with_password)
        self.assertEqual(json.loads(aws.secrets["sqlpg/master-credentials"])["host"], "db.example")
        aws.rds.create_db_instance.assert_called_once()
        aws.rds.modify_db_instance.assert_not_called()

    def test_existing_instance_without_stored_password_stops_instead_of_guessing(self):
        aws = FakeAws()
        aws.instance = {"DBInstanceStatus": "available", "Endpoint": {"Address": "db.example"}}
        with self.assertRaises(RuntimeError):
            setup_new_account.setup_rds_postgresql(aws.session, VPC)
        aws.rds.modify_db_instance.assert_not_called()
        self.assertNotIn("sqlpg/master-credentials", aws.secrets)

    def test_reset_flag_sets_instance_password_to_the_stored_one(self):
        aws = FakeAws()
        aws.instance = {"DBInstanceStatus": "available", "Endpoint": {"Address": "db.example"}}
        setup_new_account.setup_rds_postgresql(aws.session, VPC, reset_master_password=True)
        modify = aws.rds.modify_db_instance.call_args[1]
        self.assertEqual(modify["MasterUserPassword"], aws.secret_password())
        self.assertTrue(modify["ApplyImmediately"])

        first = aws.secret_password()
        setup_new_account.setup_rds_postgresql(aws.session, VPC, reset_master_password=True)
        self.assertEqual(aws.rds.modify_db_instance.call_args[1]["MasterUserPassword"], first)


class TestLambdaEnvironment(unittest.TestCase):
    def test_router_gets_both_bucket_variable_names_the_code_reads(self):
        session = MagicMock()
        lam = MagicMock()
        session.client.return_value = lam
        lam.get_function.side_effect = client_error("ResourceNotFoundException", "get_function")
        zip_path = MagicMock()
        zip_path.read_bytes.return_value = b"zip"
        vpc = {"PrivateSubnetA": "a", "PrivateSubnetB": "b", "LambdaSecurityGroupId": "sg"}

        setup_new_account.deploy_lambda_functions(
            session, "arn:role", vpc, "db.example", "sqlpg-data-2026-123", zip_path)

        router = next(c for c in lam.create_function.call_args_list
                      if c[1]["FunctionName"] == "test-infra-lambda")
        env = router[1]["Environment"]["Variables"]
        self.assertEqual(env["S3_BUCKET_NAME"], "sqlpg-data-2026-123")  # lambdas/dataset/handler.py
        self.assertEqual(env["DATA_BUCKET"], "sqlpg-data-2026-123")     # lambdas/session/lambda_function.py


class TestVpcStackState(unittest.TestCase):
    def test_failed_or_in_progress_stack_is_not_recreated(self):
        for status in ("ROLLBACK_COMPLETE", "CREATE_IN_PROGRESS", "CREATE_FAILED"):
            with self.subTest(status=status):
                session = MagicMock()
                cfn = MagicMock()
                session.client.return_value = cfn
                cfn.describe_stacks.return_value = {"Stacks": [{"StackStatus": status}]}
                with self.assertRaises(RuntimeError):
                    setup_new_account.deploy_vpc_stack(session)
                cfn.create_stack.assert_not_called()


if __name__ == "__main__":
    unittest.main()
