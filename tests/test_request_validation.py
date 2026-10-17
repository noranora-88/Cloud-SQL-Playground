"""Malformed requests must not reach database or upload operations."""

import json
import unittest
from unittest.mock import MagicMock, patch

from lambdas.query import handler as query
from lambdas.dataset import handler as dataset
from lambdas.playground import share
from lambdas.session import lambda_function as session
from lambdas.login import app as login


def event(path, body, method="POST"):
    return {"rawPath": path, "body": body, "requestContext": {
        "http": {"method": method}, "authorizer": {"lambda": {"user_id": "a11111111111"}}}}


class RequestValidationTests(unittest.TestCase):
    def test_query_rejects_non_object_bodies_before_connecting(self):
        with patch.object(query.db, "user_conn") as connection:
            for body in ('[]', 'null', '42', '"sql"', '{"sql": ["SELECT 1"]}'):
                with self.subTest(body=body):
                    self.assertEqual(query.lambda_handler(event('/api/query/execute', body), None)["statusCode"], 400)
            connection.assert_not_called()

    def test_history_rejects_invalid_limits_instead_of_throwing_or_negative_slicing(self):
        with patch.object(query, "get_query_history") as history:
            for limit in ('abc', '-1', '0', '31', '1.5'):
                request = event('/history', None, 'GET')
                request['queryStringParameters'] = {'limit': limit}
                with self.subTest(limit=limit):
                    self.assertEqual(query.lambda_handler(request, None)["statusCode"], 400)
            history.assert_not_called()

    def test_dataset_reset_never_runs_on_malformed_json_or_non_object_body(self):
        with patch.object(dataset, "reset_user_schema") as reset:
            for body in ('{', '[]', 'null', 'true', '42'):
                with self.subTest(body=body):
                    self.assertEqual(dataset.lambda_handler(event('/api/dataset/reset', body), None)["statusCode"], 400)
            reset.assert_not_called()

    def test_share_rejects_non_object_bodies_and_non_text_sql(self):
        with patch.object(share, "get_playgrounds_table") as table:
            for body in ('[]', 'null', '{"sql": 17}', '{"sql": ["SELECT 1"]}', '{"sql":"SELECT 1","title":{}}'):
                with self.subTest(body=body):
                    self.assertEqual(share.handle_share_create(event('/api/playground/share', body))["statusCode"], 400)
            table.assert_not_called()

    def test_upload_rejects_invalid_body_before_creating_a_url(self):
        with patch.object(session, "generate_upload_url") as upload:
            for body in ('{', '[]', 'null', '{"filename": ["data.csv"]}', '{"content_type": 12}'):
                with self.subTest(body=body):
                    self.assertEqual(session.lambda_handler(event('/upload-url', body), None)["statusCode"], 400)
            upload.assert_not_called()

    def test_login_service_failure_returns_only_request_id_without_issuing_token(self):
        table = MagicMock()
        table.get_item.side_effect = RuntimeError('private table ARN / secret configuration')
        with patch.object(login, "users_table", return_value=table), patch.object(login, "issue_jwt") as token:
            response = login.handler(event('/auth/login', '{"email":"student1@test.com","password":"wrong"}'),
                                     MagicMock(aws_request_id='req-login'))
            self.assertEqual(response['statusCode'], 500)
            self.assertEqual(json.loads(response['body'])['error']['message'], 'Internal error (request ID req-login)')
            token.assert_not_called()
