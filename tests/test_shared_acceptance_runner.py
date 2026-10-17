"""Safety regressions for the operator-run acceptance runner; never contacts AWS."""

import contextlib
import io
import unittest
from unittest.mock import patch

from tests import run_shared_acceptance as runner


class SharedAcceptanceSafety(unittest.TestCase):
    ACCOUNTS = {'A': ('a@test.com', 'private-password-a'), 'B': ('b@test.com', 'private-password-b')}
    SHA = '0' * 40

    def run_fake(self, responses):
        output = io.StringIO()
        with patch.object(runner.api, 'request', side_effect=responses) as call, \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = runner.run('https://example.com', self.ACCOUNTS, self.SHA)
        for secret in ('private-password-a', 'private-password-b', 'private-token-a', 'private-token-b'):
            self.assertNotIn(secret, output.getvalue())
        return code, call.call_args_list, output.getvalue()

    def preflight(self, b_status=404):
        return [(200, {'token': 'private-token-a', 'user_id': 'a11111111111'}, 'login-a'),
                (404, {}, 'empty-a'),
                (200, {'token': 'private-token-b', 'user_id': 'b22222222222'}, 'login-b'),
                (b_status, {}, 'session-b')]

    def test_existing_or_busy_b_stops_before_any_fixture_mutation(self):
        for status in (200, 409):
            with self.subTest(status=status):
                code, calls, output = self.run_fake(self.preflight(status))
                self.assertEqual(code, 1)
                self.assertEqual([(call.args[1], call.args[2]) for call in calls],
                    [('POST', '/auth/login'), ('GET', '/session'), ('POST', '/auth/login'), ('GET', '/session')])
                self.assertIn('session-b', output)

    def test_dangling_private_tables_are_not_deleted_or_overwritten(self):
        responses = self.preflight() + [
            (201, {'user_id': 'a11111111111', 'schema_name': 'user_a11111111111'}, 'create-a'),
            (200, {'tables': [{'name': 'keep_me'}]}, 'metadata-a')]
        code, calls, output = self.run_fake(responses)
        self.assertEqual(code, 1)
        self.assertFalse(any(call.args[1] == 'DELETE' or call.args[2] == '/datasets/import' for call in calls))
        self.assertIn('preserved for owner inspection', output)

    def test_unreadable_metadata_does_not_delete_an_unconfirmed_fixture(self):
        responses = self.preflight() + [
            (201, {'user_id': 'a11111111111', 'schema_name': 'user_a11111111111'}, 'create-a'),
            (500, {'error': 'unavailable'}, 'metadata-a')]
        code, calls, output = self.run_fake(responses)
        self.assertEqual(code, 1)
        self.assertFalse(any(call.args[1] == 'DELETE' for call in calls))
        self.assertIn('owner must inspect session', output)

    def test_privileged_role_fails_before_import_and_cleans_only_confirmed_fixture(self):
        tables = [{'name': f"sample_{name}.{table['name']}", 'read_only': True}
                  for name in ('school', 'shop', 'company') for table in runner.catalog.get_dataset(name)['tables']]
        responses = self.preflight() + [
            (201, {'user_id': 'a11111111111', 'schema_name': 'user_a11111111111'}, 'create-a'),
            (200, {'user_id': 'a11111111111', 'schema': 'user_a11111111111', 'tables': tables}, 'metadata-a'),
            (200, {'rows': [['user_a11111111111', 'r_a11111111111', False, False, False, 0, 0, 0, 0]]}, 'empty-footprint'),
            (200, {'rows': [['user_a11111111111', 'r_a11111111111', True, False, False]]}, 'role-a'),
            (200, {}, 'delete-a'), (404, {}, 'absent-a')]
        code, calls, output = self.run_fake(responses)
        self.assertEqual(code, 1)
        self.assertFalse(any(call.args[2] == '/datasets/import' for call in calls))
        self.assertEqual(sum(call.args[1] == 'DELETE' for call in calls), 1)
        self.assertIn('role-a', output)

    def test_non_table_or_external_owned_objects_are_preserved(self):
        tables = [{'name': f"sample_{name}.{table['name']}", 'read_only': True}
                  for name in ('school', 'shop', 'company') for table in runner.catalog.get_dataset(name)['tables']]
        for footprint in ((0, 1, 0, 1), (0, 0, 2, 1), (0, 0, 0, 1)):
            with self.subTest(footprint=footprint):
                code, calls, output = self.run_fake(self.preflight() + [
                    (201, {'user_id': 'a11111111111', 'schema_name': 'user_a11111111111'}, 'create-a'),
                    (200, {'user_id': 'a11111111111', 'schema': 'user_a11111111111', 'tables': tables}, 'metadata-a'),
                    (200, {'rows': [['user_a11111111111', 'r_a11111111111', False, False, False, *footprint]]}, 'old-footprint')])
                self.assertEqual(code, 1)
                self.assertFalse(any(call.args[1] == 'DELETE' or call.args[2] == '/datasets/import' for call in calls))
                self.assertIn('owner must inspect session', output)

    def test_lost_create_response_requires_inspection_without_delete(self):
        code, calls, output = self.run_fake(self.preflight() + [runner.api.CheckFailed('Synthetic disconnect')])
        self.assertEqual(code, 1)
        self.assertFalse(any(call.args[1] == 'DELETE' for call in calls))
        self.assertIn('owner must inspect session', output)

    def test_run_flag_is_required_before_network_or_credentials(self):
        with patch.object(runner.api, 'request') as request, contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                runner.main(['--base-url', 'https://example.com', '--deployment-revision', self.SHA], {})
        request.assert_not_called()

    def test_shared_probe_is_select_only_and_checks_column_grants_and_ownership(self):
        sql = runner.shared_sql('school', {'name': 'students'})
        self.assertTrue(sql.strip().startswith('SELECT'))
        self.assertNotIn(';', sql)
        self.assertIn('has_any_column_privilege', sql)
        self.assertIn('relowner', sql)
        self.assertIn('nspowner', sql)
