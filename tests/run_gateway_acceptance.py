"""Owner-run HTTP authentication checks; never creates sessions or executes SQL.

Uses two dedicated empty accounts. Natural expiry needs GATEWAY_EXPIRY_TOKEN,
an unmodified server-issued token for A with 6..max-wait-seconds left. An absent,
already-expired or too-fresh token is BLOCKED, never counted as natural expiry.
JWT claims and cache TTL are not independently verified configuration evidence.
Only standard library; no AWS SDK, redirects, recordings or raw response output.
"""

import argparse
import base64
import hashlib
import hmac
import json
import math
import os
import re
import time
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


READ_ROUTES = ('/session', '/datasets', '/api/schema/metadata', '/api/query/history', '/history')
DENIED = (401, 403)


class Blocked(Exception):
    """No usable evidence; message must not contain secrets or response bodies."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode()


def claims(token):
    try:
        if not isinstance(token, str) or len(token) > 16384:
            raise ValueError
        head, body, signature = token.split('.')
        header = json.loads(base64.urlsafe_b64decode(head + '=' * (-len(head) % 4)))
        value = json.loads(base64.urlsafe_b64decode(body + '=' * (-len(body) % 4)))
        if (header.get('alg') != 'HS256' or not signature or not isinstance(value, dict)
                or not re.fullmatch('[0-9a-f]{12}', value.get('sub', ''))
                or isinstance(value.get('exp'), bool) or not isinstance(value.get('exp'), (int, float))
                or not math.isfinite(value['exp'])):
            raise ValueError
        return value  # Decoding does not verify the signature; positive HTTP controls do.
    except Exception:
        raise Blocked('Invalid server-token shape') from None


def invalid_tokens(token):
    _, body, _ = token.split('.')
    head = b64(b'{"alg":"HS256","typ":"JWT"}')
    signature = b64(hmac.new(os.urandom(32), f'{head}.{body}'.encode(), hashlib.sha256).digest())
    unsigned_head = b64(b'{"alg":"none"}')
    return {'missing': None, 'malformed': 'abc.def', 'garbage': 'a.b.c',
            'wrong-key': f'{head}.{body}.{signature}',
            'unsigned': f'{unsigned_head}.{body}.'}


class Api:
    def __init__(self, base, response_limit=1_048_576):
        if not isinstance(response_limit, int) or not 1 <= response_limit <= 6_291_456:
            raise Blocked('Invalid bounded response limit')
        self.base = base.rstrip('/')
        self.response_limit = response_limit
        self.opener = build_opener(NoRedirect())

    def call(self, method, path, *, token=None, data=None, headers=None):
        body = None if data is None else json.dumps(data).encode()
        hdr = {'Accept': 'application/json'}
        if body is not None:
            hdr['Content-Type'] = 'application/json'
        if token:
            hdr['Authorization'] = f'Bearer {token}'
        hdr.update(headers or {})
        try:
            response = self.opener.open(Request(self.base + path, data=body, headers=hdr, method=method), timeout=30)
        except HTTPError as exc:
            response = exc
        except (URLError, OSError, ValueError):
            raise Blocked('HTTP transport unavailable; raw details omitted') from None
        try:
            with response:
                raw = response.read(self.response_limit + 1)
                if len(raw) > self.response_limit:
                    raise Blocked('Response exceeds evidence limit')
                try:
                    value = json.loads(raw)
                except (ValueError, UnicodeError):
                    value = None
                date = None
                try:
                    date = parsedate_to_datetime(response.headers.get('Date', '')).timestamp()
                except (ValueError, TypeError, OverflowError):
                    pass
                return response.status, value, {
                    'request_id': response.headers.get('apigw-requestid') or response.headers.get('x-amzn-requestid', ''),
                    'server_time': date,
                }
        except (OSError, TimeoutError):
            raise Blocked('HTTP response unavailable; raw details omitted') from None


def run(base, accounts, revision, cache_ttl, *, expiry_token=None, max_wait=180,
        wait_issued_token=False, api=None, now=time.time, sleep=time.sleep):
    api = api or Api(base)
    results = []
    tokens, uids = {}, {}
    print(json.dumps({'operator_reported_revision': revision, 'operator_reported_cache_ttl': cache_ttl,
                      'api_base': base, 'evidence': 'HTTP behavior; route/authorizer configuration still owner-verified'}))

    def record(step, status, evidence=None):
        row = {'step': step, 'status': status, **(evidence or {})}
        results.append(row)
        print(json.dumps(row))

    def probe(step, method, path, predicate, **kwargs):
        status, body, meta = api.call(method, path, **kwargs)
        if not meta.get('request_id'):
            raise Blocked('Response lacks Request ID evidence')
        okay = predicate(status, body)
        record(step, 'PASS' if okay else 'FAIL', {'method': method, 'path': path.split('?')[0],
               'http_status': status, 'request_id': meta['request_id']})
        return okay, body, meta

    def denial(status, body):
        return status in DENIED and isinstance(body, dict) and not any(
            key in body for key in ('user_id', 'schema_name', 'token', 'history', 'datasets', 'upload_url'))

    def identity(status, body, uid):
        return status == 200 and isinstance(body, dict) and body.get('user_id') == uid

    try:
        if set(accounts) != {'A', 'B'} or len({email.strip().lower() for email, _ in accounts.values()}) != 2:
            raise Blocked('Two distinct accounts required')
        # Complete preflight before probes; no POST/DELETE session, query, import or reset exists here.
        for actor in ('A', 'B'):
            email, password = accounts[actor]
            okay, body, _ = probe(f'{actor}: login', 'POST', '/auth/login',
                lambda s, p: s == 200 and isinstance(p, dict) and isinstance(p.get('token'), str),
                data={'email': email, 'password': password})
            if not okay:
                raise Blocked('Login control failed')
            decoded = claims(body['token'])
            uid = decoded['sub']
            if body.get('user_id') != uid or uid in uids.values() or decoded['exp'] <= now() + 10:
                raise Blocked('Login identity or lifetime control failed')
            tokens[actor], uids[actor] = body['token'], uid
            okay, _, _ = probe(f'{actor}: empty account', 'GET', '/session', lambda s, p: s == 404,
                               token=tokens[actor])
            if not okay:
                raise Blocked('Use dedicated accounts with no active or busy session')

        for actor in ('A', 'B'):
            okay, _, _ = probe(f'{actor}: history identity', 'GET', '/api/query/history',
                lambda s, p: identity(s, p, uids[actor]), token=tokens[actor])
            if not okay:
                raise Blocked('Protected-route positive control failed')
        okay, _, _ = probe('datasets control', 'GET', '/datasets',
            lambda s, p: s == 200 and isinstance(p, dict) and isinstance(p.get('datasets'), list), token=tokens['A'])
        if not okay:
            raise Blocked('Dataset positive control failed')

        for variant, token in invalid_tokens(tokens['A']).items():
            for path in READ_ROUTES:
                probe(f'{variant}: {path}', 'GET', path, denial, token=token)

        # Interleave identities over the same routes to catch shared cache/context reuse.
        for actor in ('A', 'B', 'A', 'B'):
            for path in ('/api/query/history', '/history'):
                probe(f'{actor}: alternating {path}', 'GET', path,
                    lambda s, p: identity(s, p, uids[actor]), token=tokens[actor])
        for actor, other in (('A', 'B'), ('B', 'A')):
            probe(f'{actor}: spoofed identity ignored', 'GET', f'/api/query/history?user_id={uids[other]}',
                lambda s, p: identity(s, p, uids[actor]), token=tokens[actor], headers={'X-User-Id': uids[other]})

        if not expiry_token and wait_issued_token:
            expiry_token = tokens['A']
        if not expiry_token:
            raise Blocked('Natural expiry needs GATEWAY_EXPIRY_TOKEN issued earlier for A')
        exp = claims(expiry_token)['exp']
        remaining = exp - now()
        if claims(expiry_token)['sub'] != uids['A'] or not 6 <= remaining <= max_wait - 2:
            raise Blocked('Natural expiry token must belong to A and expire within the bounded wait window')
        okay, _, meta = probe('expiry token positive control', 'GET', '/api/query/history',
            lambda s, p: identity(s, p, uids['A']), token=expiry_token)
        if not okay or meta['server_time'] is None or abs(meta['server_time'] - now()) > 5 or meta['server_time'] >= exp:
            raise Blocked('Expiry control or server clock agreement not confirmed')
        deadline = time.monotonic() + max_wait

        def wait_until(target):
            while now() < target:
                if time.monotonic() >= deadline:
                    raise Blocked('Bounded expiry wait exceeded; check clock')
                print(json.dumps({'expiry_wait_remaining_seconds': math.ceil(target - now())}), flush=True)
                sleep(min(30, target - now()))

        record('natural expiry wait', 'INFO', {'expires_at': exp, 'max_wait_seconds': max_wait})
        wait_until(exp - 5)
        okay, _, meta = probe('warm before expiry', 'GET', '/api/query/history',
            lambda s, p: identity(s, p, uids['A']), token=expiry_token)
        if not okay or meta['server_time'] is None or meta['server_time'] >= exp:
            raise Blocked('Could not warm an accepted token before expiry')
        wait_until(exp + 2)
        status, body, meta = api.call('GET', '/api/query/history', token=expiry_token)
        if not meta.get('request_id'):
            raise Blocked('Expiry response lacks Request ID evidence')
        if meta['server_time'] is None or meta['server_time'] < exp:
            raise Blocked('Server-side expiry boundary not reached')
        record('natural expiry rejection', 'PASS' if denial(status, body) else 'FAIL',
            {'method': 'GET', 'path': '/api/query/history', 'http_status': status,
             'request_id': meta['request_id'], 'server_time': meta['server_time'], 'expires_at': exp,
             'seconds_after_expiry': round(meta['server_time'] - exp, 2)})
        # A denial must not be explained by the whole API failing.
        for actor in ('A', 'B'):
            email, password = accounts[actor]
            okay, fresh, _ = probe(f'{actor}: refresh after expiry', 'POST', '/auth/login',
                lambda s, p: s == 200 and isinstance(p, dict) and p.get('user_id') == uids[actor]
                and isinstance(p.get('token'), str), data={'email': email, 'password': password})
            if not okay:
                continue
            probe(f'{actor}: fresh token after expiry', 'GET', '/api/query/history',
                lambda s, p: identity(s, p, uids[actor]), token=fresh['token'])
    except Blocked as exc:
        record('incomplete acceptance', 'BLOCKED', {'reason': str(exc)})
    except Exception:
        record('incomplete acceptance', 'BLOCKED', {'reason': 'Unexpected failure; raw details omitted'})
    summary = 'FAIL' if any(r['status'] == 'FAIL' for r in results) else (
        'BLOCKED' if any(r['status'] == 'BLOCKED' for r in results) else 'PASS')
    print(json.dumps({'gateway_acceptance': summary}))
    return results


def main(argv=None, env=None):
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', action='store_true')
    parser.add_argument('--base-url', required=True)
    parser.add_argument('--deployment-revision', required=True)
    parser.add_argument('--authorizer-cache-ttl', type=int, required=True)
    parser.add_argument('--max-wait-seconds', type=int, default=180)
    parser.add_argument('--wait-issued-token', action='store_true',
                        help='Explicitly wait for the normal login token; about two hours on current backend')
    args = parser.parse_args(argv)
    try:
        url = urlsplit(args.base_url)
        valid_url = (url.scheme == 'https' or (url.scheme == 'http' and url.hostname in ('127.0.0.1', 'localhost')))
        valid_url &= bool(url.hostname) and not (url.username or url.password or url.query or url.fragment)
        _ = url.port
    except ValueError:
        valid_url = False
    if not args.run or not valid_url or not re.fullmatch('[a-fA-F0-9]{40}', args.deployment_revision):
        parser.error('Explicit run, HTTPS API URL and full deployed revision required')
    if not 0 <= args.authorizer_cache_ttl <= 3600 or not 10 <= args.max_wait_seconds <= 10800:
        parser.error('Cache TTL must be 0..3600; bounded wait must be 10..10800 seconds')
    keys = ('GATEWAY_A_EMAIL', 'GATEWAY_A_PASSWORD', 'GATEWAY_B_EMAIL', 'GATEWAY_B_PASSWORD')
    if any(not env.get(key) for key in keys):
        parser.error('Set two dedicated account credentials in environment')
    accounts = {actor: (env[f'GATEWAY_{actor}_EMAIL'], env[f'GATEWAY_{actor}_PASSWORD']) for actor in ('A', 'B')}
    results = run(args.base_url.rstrip('/'), accounts, args.deployment_revision, args.authorizer_cache_ttl,
                  expiry_token=env.get('GATEWAY_EXPIRY_TOKEN'), max_wait=args.max_wait_seconds,
                  wait_issued_token=args.wait_issued_token)
    return 1 if any(r['status'] == 'FAIL' for r in results) else (2 if any(r['status'] == 'BLOCKED' for r in results) else 0)


if __name__ == '__main__':
    raise SystemExit(main())
