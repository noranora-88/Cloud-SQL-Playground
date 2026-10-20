import json
import os
import time
import unittest
from unittest.mock import patch

import jwt

from lambdas.login import app
from lambdas.shared import auth_utils


class RenewalTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'LOCAL': '1'})
        self.env.start()
        auth_utils._jwt_key = None
        self.user = {'email': 'student@test.com', 'user_id': '0123456789ab', 'role': 'student'}
        self.table = unittest.mock.Mock()
        self.table.get_item.return_value = {'Item': self.user}
        app._table = self.table

    def tearDown(self):
        app._table = None
        auth_utils._jwt_key = None
        self.env.stop()

    def token(self, remaining=120, **changes):
        now = int(time.time())
        claims = {'sub': self.user['user_id'], 'email': self.user['email'],
                  'role': 'student', 'iat': now - 7200 + remaining, 'exp': now + remaining}
        claims.update(changes)
        return jwt.encode(claims, auth_utils.jwt_key(), algorithm='HS256')

    def invoke(self, token=None, **event):
        headers = {'Authorization': 'Bearer ' + token} if token else {}
        response = app.handler({'rawPath': '/auth/renew', 'headers': headers,
                                'requestContext': {'http': {'method': 'POST'}}, **event}, None)
        return response['statusCode'], json.loads(response['body'])

    def test_valid_token_renews_for_two_hours_using_current_account_role(self):
        self.user['role'] = 'student-current'
        status, body = self.invoke(self.token(), body=json.dumps({'user_id': 'abcdef012345', 'role': 'admin'}))
        self.assertEqual(status, 200)
        claims = auth_utils.decode_jwt(body['token'])
        self.assertEqual(claims['sub'], self.user['user_id'])
        self.assertEqual(claims['role'], 'student-current')
        self.assertEqual(claims['exp'] - claims['iat'], 7200)
        self.assertEqual(body['server_time'], claims['iat'])
        self.table.get_item.assert_called_once_with(Key={'email': self.user['email']}, ConsistentRead=True)

    def test_early_renewal_keeps_existing_deadline(self):
        token = self.token(600)
        status, body = self.invoke(token)
        self.assertEqual(status, 200)
        self.assertEqual(body['token'], token)
        self.assertEqual(body['expires_at'], auth_utils.decode_jwt(token)['exp'])

    def test_invalid_expired_and_missing_tokens_cannot_renew(self):
        for token in (None, 'invalid', self.token(-1), self.token() + 'forged'):
            with self.subTest(token=bool(token)):
                self.assertEqual(self.invoke(token)[0], 401)
        self.table.get_item.assert_not_called()

    def test_deleted_disabled_or_reassigned_account_cannot_renew(self):
        token = self.token()
        for item in ({}, {'Item': {**self.user, 'disabled': True}},
                     {'Item': {**self.user, 'user_id': 'abcdef012345'}}):
            self.table.get_item.return_value = item
            self.assertEqual(self.invoke(token)[0], 401)

    def test_ten_explicit_renewals_each_preserve_two_hour_token_lifetime(self):
        now = int(time.time())
        previous = now + 120
        started = now - 7080
        for _ in range(10):
            claims = {'sub': self.user['user_id'], 'email': self.user['email'],
                      'role': 'student', 'exp': previous, 'iat': previous - 7200, 'auth_started_at': started}
            with patch.object(app, 'decode_jwt', return_value=claims), patch.object(app.time, 'time', return_value=previous - 120):
                status, body = self.invoke('verified-by-test-double')
            self.assertEqual(status, 200)
            decoded = jwt.decode(body['token'], auth_utils.jwt_key(), algorithms=['HS256'],
                                 options={'verify_iat': False, 'verify_exp': False})
            self.assertEqual(decoded['exp'] - decoded['iat'], 7200)
            self.assertEqual(decoded['auth_started_at'], started)
            self.assertGreater(body['expires_at'], previous)
            previous = body['expires_at']

    def test_absolute_session_cap_is_preserved_and_cannot_be_extended(self):
        now = int(time.time())
        token = self.token(120, auth_started_at=now + 120 - 86400)
        self.assertEqual(self.invoke(token)[0], 401)

    def test_near_cap_token_is_shorter_but_never_extends_absolute_deadline(self):
        now = int(time.time())
        cap = now + 600
        token = self.token(120, auth_started_at=cap - 86400)
        status, body = self.invoke(token)
        self.assertEqual(status, 200)
        self.assertEqual(body['expires_at'], cap)
        self.assertEqual(body['session_expires_at'], cap)

    def test_renewal_does_not_accept_get(self):
        self.assertEqual(self.invoke(self.token(), requestContext={'http': {'method': 'GET'}})[0], 405)

    def test_signed_but_invalid_session_lifetime_is_rejected(self):
        now = int(time.time())
        for started in (now + 1, now - 86400, 'not-a-timestamp'):
            self.assertEqual(self.invoke(self.token(auth_started_at=started))[0], 401)

    def test_disabled_account_cannot_sign_in_to_bypass_renewal_check(self):
        self.table.get_item.return_value = {'Item': {**self.user, 'disabled': True}}
        response = app.handler({'rawPath': '/auth/login',
                                'body': json.dumps({'email': self.user['email'], 'password': 'test'})}, None)
        self.assertEqual(response['statusCode'], 401)


if __name__ == '__main__':
    unittest.main()
