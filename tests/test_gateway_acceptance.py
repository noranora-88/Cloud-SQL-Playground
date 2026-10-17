"""HTTP fixture proves acceptance catches unsafe auth/cache without AWS or SQL."""

import io
import json
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from tests import run_gateway_acceptance as gateway
from tests.test_run_live_security import FakeApi, mint


class Clock:
    def __init__(self):
        self.value = 1_790_000_000.0

    def now(self):
        return self.value

    def sleep(self, seconds):
        self.value += seconds


class GatewayApi(FakeApi):
    def __init__(self, flaws=()):
        self.cache = {}
        super().__init__(flaws)

    def identity(self, headers):
        auth = {k.lower(): v for k, v in headers.items()}.get('authorization', '')
        if 'expiry_cache' in self.flaws and auth in self.cache:
            return self.cache[auth]
        answer = super().identity(headers)
        if 'expiry_cache' in self.flaws and answer[1] is None:
            self.cache[auth] = answer
        return answer

    def route(self, method, path, query, headers, body):
        if path in ('/api/query/history', '/history', '/datasets'):
            uid, denied = self.identity(headers)
            if denied:
                if 'public_history' in self.flaws and path == '/history':
                    return 200, {'user_id': 'aaaaaaaaaaaa', 'history': []}
                return denied
            if path == '/datasets':
                return 200, {'datasets': []}
            if 'shared_identity_cache' in self.flaws:
                uid = 'aaaaaaaaaaaa'
            if 'trust_header_user' in self.flaws:
                uid = headers.get('X-User-Id', uid)
            if 'outage_after_expiry' in self.flaws and time.time() > 1_790_000_030:
                return 503, {'error': 'service unavailable'}
            return 200, {'user_id': uid, 'count': 0, 'history': []}
        return super().route(method, path, query, headers, body)


def exercise(flaws=(), expiry_offset=30, existing=False, **options):
    clock = Clock()
    with patch('time.time', clock.now):
        api = GatewayApi(flaws)
        if existing:
            api.sessions['aaaaaaaaaaaa'] = {'valuable': ['preserve']}
        output = io.StringIO()
        token = None if expiry_offset is None else mint('aaaaaaaaaaaa', 'a@test.example', exp_offset=expiry_offset)
        try:
            with redirect_stdout(output):
                results = gateway.run(api.url,
                    {'A': ('a@test.example', 'pw-A-secret'), 'B': ('b@test.example', 'pw-B-secret')},
                    'a' * 40, 0, expiry_token=token, now=clock.now, sleep=clock.sleep, **options)
            return api, results, output.getvalue()
        finally:
            api.close()


class AcceptanceTests(unittest.TestCase):
    def test_secure_api_natural_expiry_and_fresh_controls_pass_without_mutation(self):
        api, rows, output = exercise()
        self.assertFalse([row for row in rows if row['status'] in ('FAIL', 'BLOCKED')])
        expiry = next(row for row in rows if row['step'] == 'natural expiry rejection')
        self.assertEqual(expiry['status'], 'PASS')
        self.assertGreaterEqual(expiry['seconds_after_expiry'], 2)
        self.assertTrue(all(method == 'GET' or (method, path) == ('POST', '/auth/login') for method, path in api.calls))
        self.assertEqual(api.sessions, {})
        self.assertNotIn('pw-A-secret', output)
        self.assertNotIn('pw-B-secret', output)
        self.assertNotRegex(output, r'eyJ[A-Za-z0-9_-]{10,}')
        self.assertIn('"gateway_acceptance": "PASS"', output)

    def test_cached_acceptance_after_real_expiry_fails(self):
        _, rows, output = exercise({'expiry_cache'})
        expiry = next(row for row in rows if row['step'] == 'natural expiry rejection')
        self.assertEqual(expiry['status'], 'FAIL')
        self.assertEqual(expiry['http_status'], 200)
        self.assertIn('"gateway_acceptance": "FAIL"', output)

    def test_shared_identity_cache_fails_positive_control(self):
        _, rows, _ = exercise({'shared_identity_cache'})
        self.assertEqual(next(row for row in rows if row['step'] == 'B: history identity')['status'], 'FAIL')

    def test_public_read_route_caught_without_writes(self):
        _, rows, _ = exercise({'public_history'})
        self.assertEqual(next(row for row in rows if row['step'] == 'missing: /history')['status'], 'FAIL')

    def test_forged_and_unsigned_acceptance_caught(self):
        for flaw, variant in (('accept_wrong_key', 'wrong-key'), ('accept_alg_none', 'unsigned')):
            with self.subTest(flaw=flaw):
                _, rows, _ = exercise({flaw})
                self.assertEqual(next(row for row in rows if row['step'] == f'{variant}: /datasets')['status'], 'FAIL')

    def test_spoofed_identity_caught(self):
        _, rows, _ = exercise({'trust_header_user'})
        self.assertEqual(next(row for row in rows if row['step'] == 'A: spoofed identity ignored')['status'], 'FAIL')

    def test_missing_expired_or_two_hour_tokens_block_natural_expiry(self):
        for offset in (None, -1, 7200):
            with self.subTest(offset=offset):
                _, rows, output = exercise(expiry_offset=offset)
                self.assertFalse(any(row['step'] == 'natural expiry rejection' for row in rows))
                self.assertEqual(rows[-1]['status'], 'BLOCKED')
                self.assertIn('"gateway_acceptance": "BLOCKED"', output)

    def test_explicit_long_wait_uses_issued_token_and_refreshes_both_controls(self):
        _, rows, output = exercise(expiry_offset=None, wait_issued_token=True, max_wait=7500)
        self.assertFalse([row for row in rows if row['status'] in ('FAIL', 'BLOCKED')])
        self.assertEqual(next(row for row in rows if row['step'] == 'A: refresh after expiry')['status'], 'PASS')
        self.assertEqual(next(row for row in rows if row['step'] == 'B: fresh token after expiry')['status'], 'PASS')
        self.assertIn('"gateway_acceptance": "PASS"', output)

    def test_existing_data_preserved(self):
        api, rows, _ = exercise(existing=True)
        self.assertEqual(api.sessions, {'aaaaaaaaaaaa': {'valuable': ['preserve']}})
        self.assertEqual(rows[-1]['status'], 'BLOCKED')
        self.assertNotIn(('DELETE', '/session'), api.calls)
        self.assertNotIn(('POST', '/session'), api.calls)

    def test_outage_does_not_pass_expiry(self):
        _, rows, output = exercise({'outage_after_expiry'})
        # Authorizer may correctly reject the expired token before a broken backend.
        # The fresh-token control still prevents the whole acceptance from passing.
        self.assertEqual(next(row for row in rows if row['step'] == 'A: fresh token after expiry')['status'], 'FAIL')
        self.assertIn('"gateway_acceptance": "FAIL"', output)

    def test_bad_token_shapes_do_not_echo_input(self):
        for token in ('password-secret', 'a.b.c', 42):
            with self.subTest(token=token), self.assertRaises(gateway.Blocked) as exc:
                gateway.claims(token)
            self.assertNotIn(str(token), str(exc.exception))

    def test_gate_and_url_validation_precede_network(self):
        env = {f'GATEWAY_{actor}_{key}': f'{actor}-{key}' for actor in ('A', 'B') for key in ('EMAIL', 'PASSWORD')}
        args = ['--run', '--base-url', 'https://example.invalid', '--deployment-revision', 'a' * 40, '--authorizer-cache-ttl', '0']
        for index, value in ((2, 'http://example.invalid'), (2, 'https://user:password-secret@example.invalid'),
                             (2, 'https://example.invalid?token=password-secret'), (4, 'short'), (6, '-1')):
            bad = list(args)
            bad[index] = value
            errors = io.StringIO()
            with patch.object(gateway, 'run') as runner, redirect_stderr(errors), self.assertRaises(SystemExit):
                gateway.main(bad, env)
            runner.assert_not_called()
            self.assertNotIn('password-secret', errors.getvalue())
        with patch.object(gateway, 'run') as runner, redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            gateway.main(args[1:], env)
        runner.assert_not_called()

    def test_redirects_not_followed(self):
        handler = gateway.NoRedirect()
        self.assertIsNone(handler.redirect_request(None, None, 302, '', {}, 'https://example.invalid/collect'))

    def test_transport_exception_redacted(self):
        api = gateway.Api('https://example.invalid')
        with patch.object(api.opener, 'open', side_effect=OSError('pw-A-secret eyJsecret')):
            with self.assertRaises(gateway.Blocked) as exc:
                api.call('POST', '/auth/login', data={'password': 'pw-A-secret'})
        self.assertNotIn('secret', str(exc.exception))

    def test_missing_request_id_blocks_instead_of_passing(self):
        api = unittest.mock.Mock()
        api.call.return_value = (200, {'token': mint('aaaaaaaaaaaa', 'a@test.example')}, {'request_id': '', 'server_time': None})
        with redirect_stdout(io.StringIO()):
            rows = gateway.run('http://127.0.0.1', {'A': ('a@test.example', 'pw-A-secret'),
                'B': ('b@test.example', 'pw-B-secret')}, 'a' * 40, 0, api=api)
        self.assertEqual(rows[-1]['status'], 'BLOCKED')
        self.assertEqual(rows[-1]['reason'], 'Response lacks Request ID evidence')

    def test_cli_exit_distinguishes_blocked_from_failure(self):
        args = ['--run', '--base-url', 'https://example.invalid', '--deployment-revision', 'a' * 40, '--authorizer-cache-ttl', '0']
        env = {f'GATEWAY_{actor}_{key}': f'{actor}-{key}' for actor in ('A', 'B') for key in ('EMAIL', 'PASSWORD')}
        for status, code in (('PASS', 0), ('FAIL', 1), ('BLOCKED', 2)):
            with self.subTest(status=status), patch.object(gateway, 'run', return_value=[{'status': status}]):
                self.assertEqual(gateway.main(args, env), code)


if __name__ == '__main__':
    unittest.main()
