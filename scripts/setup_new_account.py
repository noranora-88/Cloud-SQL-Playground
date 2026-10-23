"""One-click automated deployment script for Cloud SQL Playground on a fresh AWS Account.

This script provisions all required AWS infrastructure, databases, serverless components,
and sample datasets from scratch using standard AWS RDS PostgreSQL (db.t3.micro).

Usage:
    python scripts/setup_new_account.py [--region us-east-1] [--skip-rds-wait]
"""

import argparse
import json
import logging
import os
import secrets
import shutil
import string
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("setup_new_account")

ROOT_DIR = Path(__file__).resolve().parents[1]
CFN_VPC_TEMPLATE = ROOT_DIR / "infra" / "vpc-core.yaml"
REQUIREMENTS_FILE = ROOT_DIR / "requirements.txt"

PUBLIC_ROUTES = [
    "GET /health",
    "POST /auth/login",
    "GET /api/playground/share",
    "POST /upload-url",
    "OPTIONS /session",
    "OPTIONS /upload-url",
]

PROTECTED_ROUTES = [
    # Renewal needs a still-valid JWT; lambdas/login/app.py checks it again against the users table.
    "POST /auth/renew",
    "GET /admin/users",
    "POST /admin/users",
    "GET /admin/playgrounds",
    "GET /session",
    "POST /session",
    "DELETE /session",
    "GET /datasets",
    "POST /datasets/import",
    "POST /api/dataset/reset",
    "GET /api/schema/metadata",
    "POST /api/query/execute",
    "GET /api/query/history",
    "GET /history",
    "POST /api/playground/share",
]


def generate_secure_password(length=24):
    """Generate a cryptographically random, complex password."""
    # RDS MasterUserPassword prohibits '/', '"', '@', and space.
    alphabet = string.ascii_letters + string.digits + "!#$%^&*()-_=+"
    while True:
        pwd = "".join(secrets.choice(alphabet) for _ in range(length))
        if (any(c.islower() for c in pwd)
                and any(c.isupper() for c in pwd)
                and any(c.isdigit() for c in pwd)
                and any(c in "!#$%^&*()-_=+" for c in pwd)):
            return pwd


def get_account_info(session):
    sts = session.client("sts")
    caller = sts.get_caller_identity()
    account_id = caller["Account"]
    arn = caller["Arn"]
    logger.info(f"Target AWS Account ID: {account_id}")
    logger.info(f"Caller Identity ARN: {arn}")
    return account_id


def get_lab_role_arn(session, account_id):
    """Determine the appropriate IAM Role (default: LabRole for AWS Learner Lab)."""
    iam = session.client("iam")
    try:
        role = iam.get_role(RoleName="LabRole")
        logger.info(f"Found existing LabRole: {role['Role']['Arn']}")
        return role["Role"]["Arn"]
    except Exception:
        fallback = f"arn:aws:iam::{account_id}:role/LabRole"
        logger.warning(f"Could not fetch LabRole metadata directly, using standard ARN: {fallback}")
        return fallback


def deploy_vpc_stack(session, stack_name="sql-playground-vpc"):
    """Deploy or retrieve VPC Core CloudFormation stack."""
    cfn = session.client("cloudformation")
    logger.info(f"Checking CloudFormation stack: {stack_name}...")
    try:
        desc = cfn.describe_stacks(StackName=stack_name)
        status = desc["Stacks"][0]["StackStatus"]
        if status in ("CREATE_COMPLETE", "UPDATE_COMPLETE"):
            logger.info(f"Stack {stack_name} is already deployed ({status}).")
            outputs = {o["OutputKey"]: o["OutputValue"] for o in desc["Stacks"][0].get("Outputs", [])}
            return outputs
        raise RuntimeError(
            f"Stack {stack_name} is in state {status}. Wait for it to finish or delete the failed "
            "stack in CloudFormation, then re-run."
        )
    except ClientError as e:
        if "does not exist" not in str(e):
            raise

    logger.info(f"Creating CloudFormation stack {stack_name} from {CFN_VPC_TEMPLATE}...")
    template_body = CFN_VPC_TEMPLATE.read_text(encoding="utf-8")
    cfn.create_stack(
        StackName=stack_name,
        TemplateBody=template_body,
        Parameters=[],
        Capabilities=["CAPABILITY_IAM", "CAPABILITY_NAMED_IAM"],
        Tags=[{"Key": "Project", "Value": "Cloud-SQL-Playground"}],
    )
    logger.info(f"Waiting for stack {stack_name} CREATE_COMPLETE (takes ~1-2 minutes)...")
    waiter = cfn.get_waiter("stack_create_complete")
    waiter.wait(StackName=stack_name, WaiterConfig={"Delay": 10, "MaxAttempts": 60})
    desc = cfn.describe_stacks(StackName=stack_name)
    outputs = {o["OutputKey"]: o["OutputValue"] for o in desc["Stacks"][0].get("Outputs", [])}
    logger.info(f"VPC Stack deployed successfully: {outputs}")
    return outputs


def setup_secrets_manager(session):
    """Create or preserve JWT Secret in Secrets Manager."""
    sm = session.client("secretsmanager")
    jwt_secret_name = "jwt-secret"
    try:
        sm.describe_secret(SecretId=jwt_secret_name)
        logger.info(f"Secret {jwt_secret_name} already exists. Preserving existing signing key.")
    except ClientError as e:
        if "ResourceNotFoundException" in str(e):
            new_key = os.environ.get("JWT_SECRET_VALUE") or secrets.token_urlsafe(32)
            logger.info(f"Creating secret: {jwt_secret_name} with secure random key...")
            sm.create_secret(
                Name=jwt_secret_name,
                SecretString=json.dumps({"secret": new_key}),
                Description="JWT signing secret for Cloud SQL Playground",
            )
        else:
            raise

    return jwt_secret_name


def setup_dynamodb_tables(session):
    """Create required DynamoDB tables if they do not exist."""
    dynamodb = session.client("dynamodb")
    tables_to_create = [
        {
            "TableName": "sqlpg-users",
            "KeySchema": [{"AttributeName": "email", "KeyType": "HASH"}],
            "AttributeDefinitions": [{"AttributeName": "email", "AttributeType": "S"}],
        },
        {
            "TableName": "sqlpg-playgrounds",
            "KeySchema": [{"AttributeName": "user_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [{"AttributeName": "user_id", "AttributeType": "S"}],
        },
        {
            "TableName": "sqlpg-shares",
            "KeySchema": [{"AttributeName": "share_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [{"AttributeName": "share_id", "AttributeType": "S"}],
        },
        {
            "TableName": "sqlpg-query-history",
            "KeySchema": [
                {"AttributeName": "user_id", "KeyType": "HASH"},
                {"AttributeName": "executed_at", "KeyType": "RANGE"},
            ],
            "AttributeDefinitions": [
                {"AttributeName": "user_id", "AttributeType": "S"},
                {"AttributeName": "executed_at", "AttributeType": "N"},
            ],
        },
    ]

    existing_tables = dynamodb.list_tables()["TableNames"]
    for spec in tables_to_create:
        name = spec["TableName"]
        if name in existing_tables:
            logger.info(f"DynamoDB table already exists: {name}")
            continue
        logger.info(f"Creating DynamoDB table: {name} (On-Demand billing)...")
        dynamodb.create_table(
            TableName=name,
            KeySchema=spec["KeySchema"],
            AttributeDefinitions=spec["AttributeDefinitions"],
            BillingMode="PAY_PER_REQUEST",
            Tags=[{"Key": "Project", "Value": "Cloud-SQL-Playground"}],
        )

    # Wait for tables to become ACTIVE
    for spec in tables_to_create:
        name = spec["TableName"]
        waiter = dynamodb.get_waiter("table_exists")
        waiter.wait(TableName=name, WaiterConfig={"Delay": 5, "MaxAttempts": 20})
    logger.info("All DynamoDB tables verified active.")


def seed_demo_users(session):
    """Seed the 4 standard demo user accounts into sqlpg-users."""
    logger.info("Seeding demo users into sqlpg-users table...")
    table = session.resource("dynamodb").Table("sqlpg-users")
    
    # Import seed logic
    sys.path.insert(0, str(ROOT_DIR))
    from lambdas.login import seed_users
    results = seed_users.seed_users(table)
    logger.info(f"User seeding results: {results}")


def setup_s3_bucket(session, account_id, region):
    """Create S3 bucket and upload sample dataset CSV files."""
    s3 = session.client("s3")
    bucket_name = f"sqlpg-data-2026-{account_id}"
    
    try:
        s3.head_bucket(Bucket=bucket_name)
        logger.info(f"S3 bucket already exists: {bucket_name}")
    except ClientError:
        logger.info(f"Creating S3 bucket: {bucket_name}...")
        create_kwargs = {"Bucket": bucket_name}
        if region != "us-east-1":
            create_kwargs["CreateBucketConfiguration"] = {"LocationConstraint": region}
        s3.create_bucket(**create_kwargs)

    # Upload the sample datasets under the versioned prefix that lambdas/dataset/handler.py reads.
    sys.path.insert(0, str(ROOT_DIR))
    from lambdas.dataset import catalog
    for dataset in catalog.load_catalog().values():
        for table in dataset["tables"]:
            csv_file = ROOT_DIR / "datasets" / dataset["dataset_id"] / f"{table['name']}.csv"
            key = catalog.s3_key(dataset, table["name"])
            logger.info(f"Uploading dataset {key} to s3://{bucket_name}/{key}...")
            s3.upload_file(str(csv_file), bucket_name, key)

    return bucket_name


def save_master_secret(sm, secret_name, payload):
    """Create or update the master credentials secret."""
    body = json.dumps(payload)
    try:
        sm.describe_secret(SecretId=secret_name)
        sm.put_secret_value(SecretId=secret_name, SecretString=body)
    except ClientError as e:
        if "ResourceNotFoundException" not in str(e):
            raise
        sm.create_secret(
            Name=secret_name,
            SecretString=body,
            Description="Master RDS credentials for Cloud SQL Playground",
        )


def setup_rds_postgresql(session, vpc_outputs, skip_wait=False, reset_master_password=False):
    """Create or configure RDS PostgreSQL db.t3.micro instance (sqlpg-postgres).

    The master password is stored in Secrets Manager before the instance is created,
    so a re-run after --skip-rds-wait, a waiter timeout or a crash reuses the same
    password instead of inventing one that RDS does not know.
    """
    rds = session.client("rds")
    sm = session.client("secretsmanager")
    instance_id = "sqlpg-postgres"
    subnet_group_name = "sqlpg-subnet-group"
    master_secret_name = "sqlpg/master-credentials"

    # 1. DB Subnet Group
    try:
        rds.describe_db_subnet_groups(DBSubnetGroupName=subnet_group_name)
        logger.info(f"DB Subnet Group already exists: {subnet_group_name}")
    except ClientError as e:
        if "DBSubnetGroupNotFoundFault" in str(e):
            logger.info(f"Creating DB Subnet Group: {subnet_group_name}...")
            rds.create_db_subnet_group(
                DBSubnetGroupName=subnet_group_name,
                DBSubnetGroupDescription="Private subnets for Playground RDS",
                SubnetIds=[vpc_outputs["PrivateSubnetA"], vpc_outputs["PrivateSubnetB"]],
                Tags=[{"Key": "Project", "Value": "Cloud-SQL-Playground"}],
            )
        else:
            raise

    # 2. Check if master credentials secret already exists
    existing_password = None
    try:
        secret_val = sm.get_secret_value(SecretId=master_secret_name)
        existing_creds = json.loads(secret_val.get("SecretString", "{}"))
        existing_password = existing_creds.get("password")
        if existing_password:
            logger.info("Retrieved existing RDS master password from Secrets Manager.")
    except ClientError as e:
        if "ResourceNotFoundException" not in str(e):
            raise

    # 3. RDS PostgreSQL Instance
    endpoint = None
    instance_exists = False
    try:
        desc = rds.describe_db_instances(DBInstanceIdentifier=instance_id)
        inst = desc["DBInstances"][0]
        status = inst["DBInstanceStatus"]
        instance_exists = True
        logger.info(f"RDS Instance {instance_id} exists with status: {status}")
        if inst.get("Endpoint") and inst["Endpoint"].get("Address"):
            endpoint = inst["Endpoint"]["Address"]
    except ClientError as e:
        if "DBInstanceNotFound" in str(e):
            instance_exists = False
        else:
            raise

    def creds(password, host):
        return {"username": "postgres", "password": password, "engine": "postgres",
                "host": host, "port": 5432, "dbname": "playground"}

    if not instance_exists:
        master_password = existing_password or os.environ.get("RDS_MASTER_PASSWORD") or generate_secure_password(24)
        save_master_secret(sm, master_secret_name, creds(master_password, ""))
        logger.info(f"Creating RDS PostgreSQL instance: {instance_id} (db.t3.micro, engine 16)...")
        rds.create_db_instance(
            DBInstanceIdentifier=instance_id,
            DBInstanceClass="db.t3.micro",
            Engine="postgres",
            EngineVersion="16.9",
            MasterUsername="postgres",
            MasterUserPassword=master_password,
            DBName="playground",
            AllocatedStorage=20,
            StorageType="gp2",
            VpcSecurityGroupIds=[vpc_outputs["AuroraSecurityGroupId"]],
            DBSubnetGroupName=subnet_group_name,
            PubliclyAccessible=False,
            BackupRetentionPeriod=1,
            Tags=[{"Key": "Project", "Value": "Cloud-SQL-Playground"}],
        )
    elif reset_master_password:
        master_password = os.environ.get("RDS_MASTER_PASSWORD") or existing_password or generate_secure_password(24)
        # Secret first, then RDS; repeating this flag converges both to the stored password.
        save_master_secret(sm, master_secret_name, creds(master_password, endpoint or ""))
        logger.warning(f"Resetting the master password of existing instance {instance_id}...")
        rds.modify_db_instance(
            DBInstanceIdentifier=instance_id,
            MasterUserPassword=master_password,
            ApplyImmediately=True,
        )
        rds.get_waiter("db_instance_available").wait(
            DBInstanceIdentifier=instance_id, WaiterConfig={"Delay": 20, "MaxAttempts": 60}
        )
    elif existing_password:
        master_password = existing_password
    else:
        raise RuntimeError(
            f"RDS instance {instance_id} exists but {master_secret_name} has no password, so the "
            "script cannot know the instance's master password. Store the correct password in that "
            "secret, or re-run with --reset-master-password to set a new one on the instance."
        )

    if not endpoint:
        if skip_wait:
            logger.warning(
                f"RDS instance {instance_id} does not have an active endpoint yet and --skip-rds-wait was specified. "
                "Halting deployment before deploying Lambdas to avoid invalid DB_HOST configuration."
            )
            return None, master_secret_name

        logger.info(f"Waiting for RDS {instance_id} to become available (typically ~5-8 minutes)...")
        waiter = rds.get_waiter("db_instance_available")
        waiter.wait(DBInstanceIdentifier=instance_id, WaiterConfig={"Delay": 20, "MaxAttempts": 60})
        desc = rds.describe_db_instances(DBInstanceIdentifier=instance_id)
        endpoint = desc["DBInstances"][0]["Endpoint"]["Address"]
        logger.info(f"RDS is available! Verified endpoint: {endpoint}")

    # 4. Synchronize Secrets Manager (adds the real host)
    save_master_secret(sm, master_secret_name, creds(master_password, endpoint))
    logger.info(f"Synchronized Secrets Manager secret: {master_secret_name}")

    return endpoint, master_secret_name


def package_lambda_zip():
    """Build the clean deployment zip package containing app handlers and dependencies."""
    build_dir = ROOT_DIR / "build"
    build_dir.mkdir(exist_ok=True)
    zip_path = build_dir / "lambda_deployment.zip"
    logger.info(f"Building Lambda deployment package: {zip_path}...")

    with tempfile.TemporaryDirectory(prefix="sqlpg-pkg-") as tmp:
        stage = Path(tmp)
        # Install python dependencies
        cmd = [sys.executable, "-m", "pip", "install", "--target", str(stage), "-r", str(REQUIREMENTS_FILE)]
        subprocess.run(cmd, check=True, capture_output=True)

        # Copy source files
        sources = [ROOT_DIR / "app.py"]
        for d in ("lambdas", "datasets"):
            src_dir = ROOT_DIR / d
            if src_dir.exists():
                for p in src_dir.rglob("*"):
                    if p.is_file() and "__pycache__" not in p.parts and not p.name.startswith("test_") and p.suffix in (".py", ".csv", ".json", ".pem"):
                        sources.append(p)

        for s in sources:
            rel = s.relative_to(ROOT_DIR)
            dest = stage / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(s, dest)

        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(stage.rglob("*")):
                if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".pyc":
                    z.write(f, f.relative_to(stage).as_posix())

    logger.info(f"Lambda package created ({zip_path.stat().st_size / 1024 / 1024:.2f} MB)")
    return zip_path


def deploy_lambda_functions(session, role_arn, vpc_outputs, rds_endpoint, bucket_name, zip_path):
    """Deploy test-infra-lambda and sqlpg-cleanup."""
    lam = session.client("lambda")
    zip_bytes = zip_path.read_bytes()

    subnets = [vpc_outputs["PrivateSubnetA"], vpc_outputs["PrivateSubnetB"]]
    sg_ids = [vpc_outputs["LambdaSecurityGroupId"]]

    # 1. Router Lambda: test-infra-lambda
    router_name = "test-infra-lambda"
    router_env = {
        "DB_HOST": rds_endpoint,
        "DB_PORT": "5432",
        "DB_NAME": "playground",
        "DB_SECRET_NAME": "sqlpg/master-credentials",
        "JWT_SECRET_NAME": "jwt-secret",
        "USERS_TABLE": "sqlpg-users",
        "PLAYGROUNDS_TABLE": "sqlpg-playgrounds",
        "DATA_BUCKET": bucket_name,
        "S3_BUCKET_NAME": bucket_name,
        "IDLE_MINUTES": "30",
        "STAGE": "dev",
    }
    
    try:
        lam.get_function(FunctionName=router_name)
        logger.info(f"Updating code & config for {router_name}...")
        lam.update_function_code(FunctionName=router_name, ZipFile=zip_bytes)
        lam.get_waiter("function_updated").wait(FunctionName=router_name)
        lam.update_function_configuration(
            FunctionName=router_name,
            Environment={"Variables": router_env},
            Timeout=15,
            MemorySize=128,
            VpcConfig={"SubnetIds": subnets, "SecurityGroupIds": sg_ids},
        )
    except ClientError as e:
        if "ResourceNotFoundException" in str(e):
            logger.info(f"Creating Lambda function: {router_name}...")
            lam.create_function(
                FunctionName=router_name,
                Runtime="python3.12",
                Role=role_arn,
                Handler="app.lambda_handler",
                Code={"ZipFile": zip_bytes},
                Timeout=15,
                MemorySize=128,
                VpcConfig={"SubnetIds": subnets, "SecurityGroupIds": sg_ids},
                Environment={"Variables": router_env},
                Tags={"Project": "Cloud-SQL-Playground"},
            )
        else:
            raise

    # 2. Cleanup Lambda: sqlpg-cleanup
    cleanup_name = "sqlpg-cleanup"
    cleanup_env = {
        "DB_HOST": rds_endpoint,
        "DB_NAME": "playground",
        "DB_SECRET_NAME": "sqlpg/master-credentials",
        "PLAYGROUNDS_TABLE": "sqlpg-playgrounds",
        "IDLE_MINUTES": "30",
        "DRY_RUN": "true",
    }
    try:
        lam.get_function(FunctionName=cleanup_name)
        logger.info(f"Updating code & config for {cleanup_name}...")
        lam.update_function_code(FunctionName=cleanup_name, ZipFile=zip_bytes)
        lam.get_waiter("function_updated").wait(FunctionName=cleanup_name)
        lam.update_function_configuration(
            FunctionName=cleanup_name,
            Environment={"Variables": cleanup_env},
            Timeout=120,
            MemorySize=256,
            VpcConfig={"SubnetIds": subnets, "SecurityGroupIds": sg_ids},
        )
    except ClientError as e:
        if "ResourceNotFoundException" in str(e):
            logger.info(f"Creating Lambda function: {cleanup_name}...")
            lam.create_function(
                FunctionName=cleanup_name,
                Runtime="python3.12",
                Role=role_arn,
                Handler="lambdas.cleanup.app.handler",
                Code={"ZipFile": zip_bytes},
                Timeout=120,
                MemorySize=256,
                VpcConfig={"SubnetIds": subnets, "SecurityGroupIds": sg_ids},
                Environment={"Variables": cleanup_env},
                Tags={"Project": "Cloud-SQL-Playground"},
            )
        else:
            raise

    logger.info("Lambda functions deployed successfully.")
    return router_name, cleanup_name


def setup_api_gateway(session, router_func_name, account_id, region):
    """Create HTTP API v2 with JwtLambdaAuthorizer and explicit routes matching docs/api.md."""
    apigw = session.client("apigatewayv2")
    lam = session.client("lambda")
    api_name = "sqlpg-http-api"

    # 1. Find or create API
    api_id = None
    apis = apigw.get_apis()["Items"]
    for a in apis:
        if a["Name"] == api_name:
            api_id = a["ApiId"]
            logger.info(f"Found existing HTTP API: {api_name} (ID: {api_id})")
            break

    if not api_id:
        logger.info(f"Creating HTTP API v2: {api_name} with CORS enabled...")
        res = apigw.create_api(
            Name=api_name,
            ProtocolType="HTTP",
            CorsConfiguration={
                "AllowOrigins": ["*"],
                "AllowMethods": ["GET", "POST", "PUT", "DELETE", "OPTIONS"],
                "AllowHeaders": ["authorization", "content-type", "x-user-id"],
                "MaxAge": 300,
            },
            Tags={"Project": "Cloud-SQL-Playground"},
        )
        api_id = res["ApiId"]

    # 2. Integration
    router_arn = f"arn:aws:lambda:{region}:{account_id}:function:{router_func_name}"
    integrations = apigw.get_integrations(ApiId=api_id)["Items"]
    integration_id = None
    for integ in integrations:
        if integ.get("IntegrationUri") == router_arn:
            integration_id = integ["IntegrationId"]
            break

    if not integration_id:
        logger.info(f"Creating API Gateway integration for {router_func_name}...")
        res = apigw.create_integration(
            ApiId=api_id,
            IntegrationType="AWS_PROXY",
            IntegrationMethod="POST",
            IntegrationUri=router_arn,
            PayloadFormatVersion="2.0",
        )
        integration_id = res["IntegrationId"]

    # 3. Create Lambda Authorizer
    authorizers = apigw.get_authorizers(ApiId=api_id)["Items"]
    authorizer_id = None
    authorizer_name = "JwtLambdaAuthorizer"
    for auth in authorizers:
        if auth["Name"] == authorizer_name:
            authorizer_id = auth["AuthorizerId"]
            break

    if not authorizer_id:
        logger.info("Creating JwtLambdaAuthorizer in API Gateway...")
        res = apigw.create_authorizer(
            ApiId=api_id,
            Name=authorizer_name,
            AuthorizerType="REQUEST",
            AuthorizerPayloadFormatVersion="2.0",
            AuthorizerResultTtlInSeconds=0,
            EnableSimpleResponses=True,
            IdentitySource=["$request.header.Authorization"],
            AuthorizerUri=f"arn:aws:apigateway:{region}:lambda:path/2015-03-31/functions/{router_arn}/invocations",
        )
        authorizer_id = res["AuthorizerId"]

    # 4. Explicit Routes matching docs/api.md
    existing_routes = {r["RouteKey"]: r["RouteId"] for r in apigw.get_routes(ApiId=api_id)["Items"]}

    for route_key in PUBLIC_ROUTES:
        if route_key not in existing_routes:
            logger.info(f"Creating public route: {route_key} (Authorization: NONE)")
            apigw.create_route(
                ApiId=api_id,
                RouteKey=route_key,
                Target=f"integrations/{integration_id}",
                AuthorizationType="NONE",
            )

    for route_key in PROTECTED_ROUTES:
        if route_key not in existing_routes:
            logger.info(f"Creating protected route: {route_key} (Authorization: CUSTOM)")
            apigw.create_route(
                ApiId=api_id,
                RouteKey=route_key,
                Target=f"integrations/{integration_id}",
                AuthorizationType="CUSTOM",
                AuthorizerId=authorizer_id,
            )

    # 5. Default stage with auto-deploy
    stages = apigw.get_stages(ApiId=api_id)["Items"]
    has_stage = any(s.get("StageName") == "$default" for s in stages)
    if not has_stage:
        logger.info("Creating $default stage with auto-deploy...")
        apigw.create_stage(ApiId=api_id, StageName="$default", AutoDeploy=True)

    # 6. Permissions for API Gateway to invoke Lambda (for both Proxy and Authorizer)
    for stmt_id, source_path in (
        (f"AllowAPIGW-Proxy-{api_id}", "/*/*"),
        (f"AllowAPIGW-Authorizer-{api_id}", f"/authorizers/{authorizer_id}"),
    ):
        try:
            lam.add_permission(
                FunctionName=router_func_name,
                StatementId=stmt_id,
                Action="lambda:InvokeFunction",
                Principal="apigateway.amazonaws.com",
                SourceArn=f"arn:aws:execute-api:{region}:{account_id}:{api_id}{source_path}",
            )
        except ClientError as e:
            if "ResourceConflictException" not in str(e):
                raise

    endpoint_url = f"https://{api_id}.execute-api.{region}.amazonaws.com"
    logger.info(f"API Gateway Endpoint URL: {endpoint_url}")
    return endpoint_url


def setup_eventbridge_rule(session, cleanup_func_name, account_id, region):
    """Create EventBridge rule sqlpg-cleanup-every-5min (disabled by default)."""
    events = session.client("events")
    lam = session.client("lambda")
    rule_name = "sqlpg-cleanup-every-5min"
    cleanup_arn = f"arn:aws:lambda:{region}:{account_id}:function:{cleanup_func_name}"

    logger.info(f"Configuring EventBridge Rule: {rule_name}...")
    events.put_rule(
        Name=rule_name,
        ScheduleExpression="rate(5 minutes)",
        State="DISABLED",
        Description="Automated cascade cleanup rule for expired playgrounds",
        Tags=[{"Key": "Project", "Value": "Cloud-SQL-Playground"}],
    )
    events.put_targets(
        Rule=rule_name,
        Targets=[{"Id": "Cleanup", "Arn": cleanup_arn}],
    )

    try:
        lam.add_permission(
            FunctionName=cleanup_func_name,
            StatementId="AllowEventBridgeSchedule",
            Action="lambda:InvokeFunction",
            Principal="events.amazonaws.com",
            SourceArn=f"arn:aws:events:{region}:{account_id}:rule/{rule_name}",
        )
        logger.info("Granted EventBridge permission to invoke cleanup Lambda.")
    except ClientError as e:
        if "ResourceConflictException" not in str(e):
            raise


def main():
    parser = argparse.ArgumentParser(description="Provision Cloud SQL Playground onto a fresh AWS account.")
    parser.add_argument("--region", default=os.environ.get("AWS_DEFAULT_REGION", "us-east-1"), help="AWS Region (default: us-east-1)")
    parser.add_argument("--skip-rds-wait", action="store_true", help="Do not block waiting for RDS PostgreSQL creation")
    parser.add_argument("--reset-master-password", action="store_true",
                        help="Set an existing RDS instance's master password to the one in Secrets Manager (or a new one)")
    args = parser.parse_args()

    session = boto3.Session(region_name=args.region)
    account_id = get_account_info(session)
    role_arn = get_lab_role_arn(session, account_id)

    print("\n=================================================================")
    print("      🚀 STARTING FULL CLOUD SQL PLAYGROUND PROVISIONING        ")
    print("=================================================================\n")

    # Step 1: Network
    logger.info(">>> STEP 1: Deploying VPC, Subnets, Endpoints & Security Groups...")
    vpc_outputs = deploy_vpc_stack(session)

    # Step 2: Secrets
    logger.info(">>> STEP 2: Configuring Secrets Manager...")
    setup_secrets_manager(session)

    # Step 3: DynamoDB & Demo Users
    logger.info(">>> STEP 3: Setting up DynamoDB Tables & Seeding Demo Users...")
    setup_dynamodb_tables(session)
    seed_demo_users(session)

    # Step 4: S3 Bucket & Datasets
    logger.info(">>> STEP 4: Creating S3 Bucket & Uploading Datasets...")
    bucket_name = setup_s3_bucket(session, account_id, args.region)

    # Step 5: RDS PostgreSQL (db.t3.micro)
    logger.info(">>> STEP 5: Provisioning RDS PostgreSQL (sqlpg-postgres, db.t3.micro)...")
    rds_endpoint, _ = setup_rds_postgresql(
        session, vpc_outputs, skip_wait=args.skip_rds_wait, reset_master_password=args.reset_master_password)

    if not rds_endpoint:
        print("\n=================================================================")
        print("      ⚠️ RDS CREATION IN PROGRESS (ASYNC MODE)                   ")
        print("=================================================================\n")
        print("RDS PostgreSQL is creating or restarting and has not received an endpoint yet.")
        print("Once the RDS instance reaches 'available', re-run this script without --skip-rds-wait")
        print("to complete Lambda and API Gateway deployment.\n")
        return

    # Step 6: Package & Deploy Lambdas
    logger.info(">>> STEP 6: Packaging & Deploying Lambda Functions...")
    zip_path = package_lambda_zip()
    router_name, cleanup_name = deploy_lambda_functions(session, role_arn, vpc_outputs, rds_endpoint, bucket_name, zip_path)

    # Step 7: API Gateway & EventBridge
    logger.info(">>> STEP 7: Configuring API Gateway & EventBridge Scheduler...")
    api_url = setup_api_gateway(session, router_name, account_id, args.region)
    setup_eventbridge_rule(session, cleanup_name, account_id, args.region)

    print("\n=================================================================")
    print("      ✅ PROVISIONING COMPLETE & SYSTEM READY FOR USE!           ")
    print("=================================================================\n")
    print(f"📌 API Gateway Base URL : {api_url}")
    print(f"📌 RDS Database Endpoint: {rds_endpoint}")
    print(f"📌 S3 Data Bucket       : {bucket_name}")
    print(f"📌 Router Lambda        : {router_name}")
    print(f"📌 Cleanup Lambda       : {cleanup_name} (DRY_RUN=true, Schedule=DISABLED)")
    print("\nTo verify the deployment with live E2E checks, set E2E_EMAIL and E2E_PASSWORD")
    print("to a dedicated demo account, then run:")
    print(f"  python tests/run_live_e2e.py --base-url {api_url} --run\n")


if __name__ == "__main__":
    main()
