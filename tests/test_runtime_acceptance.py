"""Runtime ownership/preflight regression proof without database changes."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from tests import run_runtime_acceptance as runtime
from tests.run_gateway_acceptance import Api, Blocked
from tests.test_run_live_security import mint


ACCOUNTS = {'A': ('a@test.example', 'pw-A-secret'), 'B': ('b@test.example', 'pw-B-secret')}


class ScriptApi:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def call(self, method, path, **kwargs):
        self.calls.append((method, path, kwargs))
        status, body = self.answers.pop(0)
        return status, body, {'request_id': f'fixture-{len(self.calls)}'}


def login(actor):
    uid = 'aaaaaaaaaaaa' if actor == 'A' else 'bbbbbbbbbbbb'
    return (200, {'user_id': uid, 'token': mint(uid, ACCOUNTS[actor][0])})


def preflight():
    return [login('A'), (404, {}), login('B'), (404, {})]


def metadata():
    return (200, {'user_id': 'aaaaaaaaaaaa', 'schema': 'user_aaaaaaaaaaaa',
        'tables': [{'name': f"sample_{name}.{table['name']}", 'read_only': True}
            for name in ('school', 'shop', 'company') for table in runtime.catalog.get_dataset(name)['tables']]})


def exercise(answers):
    api = ScriptApi(answers)
    output = io.StringIO()
    with redirect_stdout(output):
        rows = runtime.run('http://127.0.0.1', ACCOUNTS, 'a' * 40, api=api)
    return rows, api.calls, output.getvalue()


class SafetyTests(unittest.TestCase):
    def test_existing_session_blocks_without_any_mutation(self):
        rows, calls, output = exercise([login('A'), (200, {'user_id': 'aaaaaaaaaaaa'})])
        self.assertEqual([path for method, path, _ in calls if method != 'GET'], ['/auth/login'])
        self.assertIn('"runtime_acceptance": "BLOCKED"', output)
        self.assertEqual(rows[-1]['status'], 'BLOCKED')

    def test_second_account_busy_still_blocks_before_creation(self):
        _, calls, _ = exercise(preflight()[:-1] + [(409, {})])
        self.assertFalse(any(method != 'GET' and path != '/auth/login' for method, path, _ in calls))

    def test_create_identity_mismatch_preserved_not_deleted(self):
        rows, calls, output = exercise(preflight() + [(201, {'user_id': 'bbbbbbbbbbbb', 'schema_name': 'user_bbbbbbbbbbbb'})])
        self.assertFalse(any(method == 'DELETE' for method, _, _ in calls))
        self.assertEqual(rows[-1]['step'], 'A: owner inspection required')
        self.assertIn('"runtime_acceptance": "FAIL"', output)

    def test_existing_private_tables_preserved(self):
        create = (201, {'user_id': 'aaaaaaaaaaaa', 'schema_name': 'user_aaaaaaaaaaaa'})
        private = (200, {'user_id': 'aaaaaaaaaaaa', 'schema': 'user_aaaaaaaaaaaa',
                        'tables': [{'name': 'valuable', 'read_only': False}]})
        _, calls, output = exercise(preflight() + [create, private])
        self.assertFalse(any(method == 'DELETE' or path == '/api/query/execute' for method, path, _ in calls))
        self.assertIn('Unconfirmed fixture preserved', output)

    def test_unreadable_metadata_preserved(self):
        create = (201, {'user_id': 'aaaaaaaaaaaa', 'schema_name': 'user_aaaaaaaaaaaa'})
        _, calls, _ = exercise(preflight() + [create, (500, {'error': 'password-secret'})])
        self.assertFalse(any(method == 'DELETE' for method, _, _ in calls))

    def test_lost_create_response_requires_owner_inspection(self):
        rows, calls, output = exercise(preflight() + [Blocked('Synthetic disconnect')])
        self.assertFalse(any(method == 'DELETE' for method, _, _ in calls))
        self.assertEqual(rows[-1]['step'], 'A: owner inspection required')
        self.assertIn('"runtime_acceptance": "BLOCKED"', output)

    def test_privileged_role_preserved_before_ownership_confirmation(self):
        create = (201, {'user_id': 'aaaaaaaaaaaa', 'schema_name': 'user_aaaaaaaaaaaa'})
        rows, calls, output = exercise(preflight() + [create, metadata(),
            (200, {'rows': [['user_aaaaaaaaaaaa', 'r_aaaaaaaaaaaa', True, False, False, 0, 0, 0, 0]]})])
        self.assertEqual(sum(method == 'DELETE' for method, _, _ in calls), 0)
        queries = [kw['data']['sql'] for _, path, kw in calls if path == '/api/query/execute']
        self.assertEqual(len(queries), 1)
        self.assertTrue(queries[0].startswith('SELECT'))
        self.assertEqual(rows[-1]['status'], 'BLOCKED')
        self.assertIn('"runtime_acceptance": "BLOCKED"', output)
        self.assertNotIn('pw-A-secret', output)
        self.assertNotRegex(output, r'eyJ[A-Za-z0-9_-]{10,}')

    def test_old_enum_function_or_external_owned_object_preserved(self):
        create = (201, {'user_id': 'aaaaaaaaaaaa', 'schema_name': 'user_aaaaaaaaaaaa'})
        for footprint in ((0, 1, 0, 1), (0, 0, 2, 1), (0, 0, 0, 1)):
            with self.subTest(footprint=footprint):
                _, calls, output = exercise(preflight() + [create, metadata(),
                    (200, {'rows': [['user_aaaaaaaaaaaa', 'r_aaaaaaaaaaaa', False, False, False, *footprint]]})])
                self.assertFalse(any(method == 'DELETE' for method, _, _ in calls))
                self.assertIn('Unconfirmed fixture preserved', output)

    def test_later_failure_cleans_only_footprint_confirmed_fixture(self):
        create = (201, {'user_id': 'aaaaaaaaaaaa', 'schema_name': 'user_aaaaaaaaaaaa'})
        _, calls, output = exercise(preflight() + [create, metadata(),
            (200, {'rows': [['user_aaaaaaaaaaaa', 'r_aaaaaaaaaaaa', False, False, False, 0, 0, 0, 0]]}),
            (500, {}), (200, {}), (404, {})])
        self.assertEqual(sum(method == 'DELETE' for method, _, _ in calls), 1)
        self.assertIn('"runtime_acceptance": "FAIL"', output)

    def test_missing_gate_blocks_network(self):
        args = ['--base-url', 'https://example.invalid', '--deployment-revision', 'a' * 40]
        with patch.object(runtime, 'run') as run, redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            runtime.main(args, {})
        run.assert_not_called()

    def test_runtime_response_cap_allows_two_mib_but_stays_bounded(self):
        value = {'rows': [['x' * 2_000_000]]}
        encoded = json.dumps(value).encode()
        class Response:
            status, headers = 200, {'x-amzn-requestid': 'fixture'}
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, limit): return encoded[:limit]
        client = Api('http://127.0.0.1', response_limit=3_145_728)
        with patch.object(client.opener, 'open', return_value=Response()):
            self.assertEqual(client.call('GET', '/session')[1], value)
        client = Api('http://127.0.0.1')
        with patch.object(client.opener, 'open', return_value=Response()), self.assertRaises(Blocked):
            client.call('GET', '/session')


if __name__ == '__main__':
    unittest.main()
