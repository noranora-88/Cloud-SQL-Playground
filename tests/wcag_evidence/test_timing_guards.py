import unittest

from timing_guards import action, rotation, verify_completion


class NaturalTimeGuards(unittest.TestCase):
    def setUp(self):
        self.state = dict(started=1000, original_expiry=8200, expires=8200, cap=87400, renewals=0)

    def test_waits_until_real_renewal_window(self):
        self.assertEqual(action(self.state, 8019), 'wait')
        self.assertEqual(action(self.state, 8020), 'renew')

    def test_missed_renewal_never_logs_in_to_hide_gap(self):
        self.assertEqual(action(self.state, 8200), 'missed_renewal')

    def test_original_expiry_is_tested_after_two_real_hours(self):
        self.state['expires'] = 15220
        self.assertEqual(action(self.state, 8204), 'wait')
        self.assertEqual(action(self.state, 8205), 'original_expired')

    def test_final_token_is_not_renewed(self):
        self.state.update(expires=87400, original_expired_checked=True)
        self.assertEqual(action(self.state, 87339), 'wait')
        self.assertEqual(action(self.state, 87340), 'precap')
        self.state['precap_checked'] = True
        self.assertEqual(action(self.state, 87404), 'wait')
        self.assertEqual(action(self.state, 87405), 'cap_expired')

    def test_missed_precap_cannot_be_replaced_by_postcap_check(self):
        self.state.update(expires=87400, original_expired_checked=True)
        self.assertEqual(action(self.state, 87401), 'missed_precap')

    def test_rotation_preserves_original_signed_cap(self):
        old = dict(sub='synthetic', iat=1000, auth_started_at=1000, exp=8200)
        new = dict(sub='synthetic', iat=8020, auth_started_at=1000, exp=15220)
        rotation(old, new, 1000, 87400)
        new['auth_started_at'] = 8020
        with self.assertRaises(AssertionError):
            rotation(old, new, 1000, 87400)

    def test_rotation_requires_real_extension_and_shortens_at_cap(self):
        old = dict(sub='synthetic', iat=78220, auth_started_at=1000, exp=85420)
        new = dict(sub='synthetic', iat=85240, auth_started_at=1000, exp=87400)
        rotation(old, new, 1000, 87400)
        new['exp'] = 92440
        with self.assertRaises(AssertionError):
            rotation(old, new, 1000, 87400)

    def test_pass_requires_full_elapsed_day_and_all_evidence(self):
        self.state.update(expires=87400, renewals=12, original_expired_checked=True, precap_checked=True)
        verify_completion(self.state, 86405)
        with self.assertRaises(AssertionError):
            verify_completion(self.state, 86399)
        self.state['renewals'] = 9
        with self.assertRaises(AssertionError):
            verify_completion(self.state, 86405)
        self.state.update(renewals=12, precap_checked=False)
        with self.assertRaises(AssertionError):
            verify_completion(self.state, 86405)


if __name__ == '__main__':
    unittest.main()
