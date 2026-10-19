def rotation(previous, current, started, cap):
    assert current['auth_started_at'] == previous['auth_started_at'] == started
    assert current['sub'] == previous['sub']
    assert current['iat'] >= previous['iat']
    assert 0 < current['exp'] - current['iat'] <= 7200
    assert previous['exp'] < current['exp'] <= cap
    assert current['exp'] == min(current['iat'] + 7200, cap)


def action(state, now):
    if now >= state['cap'] + 5:
        return 'cap_expired'
    if not state.get('original_expired_checked') and now >= state['original_expiry'] + 5:
        return 'original_expired'
    if state['expires'] < state['cap'] and now >= state['expires'] - 180:
        return 'renew' if now < state['expires'] else 'missed_renewal'
    if state['expires'] == state['cap'] and not state.get('precap_checked') and now >= state['cap'] - 60:
        return 'precap' if now < state['cap'] else 'missed_precap'
    return 'wait'


def verify_completion(state, elapsed):
    assert state['renewals'] >= 10 and state.get('precap_checked') and state.get('original_expired_checked')
    assert state['expires'] == state['cap']
    assert elapsed >= 86400
