"""Owner-run Lambda/RDS acceptance on two dedicated empty disposable accounts.

Creates private fixtures only: 5,000-row wide RETURNING/CTE writes, 800-table
reset, three timeouts, and recovery/isolation controls. Never writes shared data.
Deletes only fixtures confirmed empty via metadata before mutation. Unconfirmed
created sessions are preserved for owner inspection. No AWS SDK or raw body logs.
CloudWatch MaxMemoryUsed/duration and deployed revision remain owner-provided.
"""

import argparse
import json
import os
import re
import time
from urllib.parse import urlsplit

from lambdas.dataset import catalog
from tests.run_gateway_acceptance import Api, Blocked, claims
from tests.fixture_guard import SQL as EMPTY_PRIVATE_SQL, empty_rows


class Failed(Exception):
    pass


def bounded_returning(body, total=5000):
    rows = body.get('rows')
    return (body.get('status') == 'success' and isinstance(rows, list) and 0 < len(rows) <= 1000
            and body.get('truncated') is True and body.get('total_rows') in (None, total)
            and len(json.dumps(rows).encode()) <= 2_097_152)


def run(base, accounts, revision, *, api=None):
    api = api or Api(base, response_limit=3_145_728)  # Results can contain up to 2 MiB of rows.
    results, tokens, uids, candidates, owned = [], {}, {}, set(), set()
    expected_tables = {f"sample_{name}.{table['name']}" for name in ('school', 'shop', 'company')
                       for table in catalog.get_dataset(name)['tables']}
    school_counts = {table['name']: table['rows'] for table in catalog.get_dataset('school')['tables']}
    print(json.dumps({'operator_reported_revision': revision, 'api_base': base,
                      'scope': 'private disposable fixtures; Lambda metrics still owner-reported'}))

    def record(step, status, **evidence):
        row = {'step': step, 'status': status, **evidence}
        results.append(row)
        print(json.dumps(row))

    def check(actor, step, method, path, statuses, predicate=lambda p: True, failure_status='FAIL', **kwargs):
        started = time.monotonic()
        status, body, meta = api.call(method, path, **kwargs)
        if not meta.get('request_id'):
            raise Blocked('Missing Request ID evidence')
        good = status in statuses and isinstance(body, dict) and predicate(body)
        record(f'{actor}: {step}', 'PASS' if good else failure_status, method=method, path=path,
               http_status=status, request_id=meta['request_id'], seconds=round(time.monotonic() - started, 2))
        if not good:
            if failure_status == 'BLOCKED':
                raise Blocked('Preflight incomplete')
            raise Failed('Response contract failed; raw details omitted')
        return body

    def query(actor, step, sql, predicate=lambda p: p.get('status') == 'success', statuses=(200,), failure_status='FAIL'):
        return check(actor, step, 'POST', '/api/query/execute', statuses, predicate,
                     failure_status=failure_status, token=tokens[actor], data={'sql': sql})

    def count(actor, step, sql, expected):
        return query(actor, step, sql, lambda body: body.get('rows') == expected)

    try:
        if set(accounts) != {'A', 'B'} or len({email.strip().lower() for email, _ in accounts.values()}) != 2:
            raise Blocked('Two distinct dedicated accounts required')
        for actor in ('A', 'B'):
            email, password = accounts[actor]
            body = check(actor, 'login', 'POST', '/auth/login', (200,),
                lambda p: isinstance(p.get('token'), str), data={'email': email, 'password': password})
            token_claims = claims(body['token'])
            uid = token_claims['sub']
            if body.get('user_id') != uid or uid in uids.values() or token_claims['exp'] < time.time() + 600:
                raise Blocked('Account identity or token lifetime control failed')
            tokens[actor], uids[actor] = body['token'], uid
            check(actor, 'empty starting account', 'GET', '/session', (404,), failure_status='BLOCKED', token=tokens[actor])

        for actor in ('A', 'B'):
            candidates.add(actor)  # A lost POST response can still have created a session.
            status, body, meta = api.call('POST', '/session', token=tokens[actor])
            good = (status == 201 and isinstance(body, dict) and body.get('user_id') == uids[actor]
                    and body.get('schema_name') == f'user_{uids[actor]}' and bool(meta.get('request_id')))
            record(f'{actor}: create private fixture', 'PASS' if good else 'FAIL', method='POST', path='/session',
                   http_status=status, request_id=meta.get('request_id', ''))
            if not good:
                raise Failed('Fixture identity not confirmed')
            for attempt in range(10):
                status, body, meta = api.call('GET', '/api/schema/metadata', token=tokens[actor])
                if status != 409:
                    break
                time.sleep(.5)
            tables = body.get('tables') if isinstance(body, dict) else None
            empty = (status == 200 and isinstance(body, dict) and body.get('schema') == f'user_{uids[actor]}'
                and body.get('user_id') == uids[actor] and isinstance(tables, list)
                and all(isinstance(table, dict) and table.get('read_only') is True for table in tables))
            if not empty or not meta.get('request_id'):
                raise Blocked('Private ownership/empty schema not confirmed; fixture preserved')
            query(actor, 'empty private object footprint', EMPTY_PRIVATE_SQL,
                  lambda p: p.get('rows') == empty_rows(uids[actor]), failure_status='BLOCKED')
            owned.add(actor)
            shared_ok = len(tables) == len(expected_tables) and {table.get('name') for table in tables} == expected_tables
            record(f'{actor}: empty private/shared metadata', 'PASS' if shared_ok else 'FAIL', method='GET',
                   path='/api/schema/metadata', http_status=status, request_id=meta['request_id'])
            if not shared_ok:
                raise Failed('Shared samples missing or inconsistent')

        query('B', 'other tenant marker', 'CREATE TABLE runtime_keep (id int PRIMARY KEY)')
        query('B', 'other tenant marker row', 'INSERT INTO runtime_keep VALUES (17)')
        count('B', 'shared baseline', 'SELECT count(*) FROM sample_school.students', [[50]])
        query('A', 'returning fixture', 'CREATE TABLE runtime_rows (id int PRIMARY KEY, payload text)')
        query('A', 'wide INSERT RETURNING',
            "INSERT INTO runtime_rows SELECT n, repeat('x',4096) FROM generate_series(1,5000) n RETURNING id,payload", bounded_returning)
        count('A', 'all INSERT writes committed', 'SELECT count(*) FROM runtime_rows', [[5000]])
        query('A', 'wide UPDATE RETURNING', "UPDATE runtime_rows SET payload=repeat('y',4096) RETURNING id,payload", bounded_returning)
        count('A', 'all UPDATE writes committed', "SELECT count(*) FROM runtime_rows WHERE payload=repeat('y',4096)", [[5000]])
        query('A', 'wide DELETE RETURNING', 'DELETE FROM runtime_rows RETURNING id,payload', bounded_returning)
        count('A', 'all DELETE writes committed', 'SELECT count(*) FROM runtime_rows', [[0]])
        query('A', 'writable INSERT CTE',
            "WITH made AS (INSERT INTO runtime_rows SELECT n, repeat('z',4096) FROM generate_series(1,5000) n RETURNING id) SELECT id FROM made", bounded_returning)
        count('A', 'all CTE INSERT writes committed', 'SELECT count(*) FROM runtime_rows', [[5000]])
        query('A', 'writable DELETE CTE',
            'WITH gone AS (DELETE FROM runtime_rows RETURNING id) SELECT id FROM gone', bounded_returning)
        count('A', 'all CTE DELETE writes committed', 'SELECT count(*) FROM runtime_rows', [[0]])

        for offset in range(0, 800, 100):
            query('A', f'large schema tables {offset + 1}..{offset + 100}',
                f"DO $$ BEGIN FOR n IN {offset}..{offset + 99} LOOP EXECUTE 'CREATE TABLE runtime_extra_' || n || ' (id int PRIMARY KEY, payload text)'; END LOOP; END $$")
        query('A', 'enum fixture', "CREATE TYPE runtime_mood AS ENUM ('ok')")
        query('A', 'quoted name fixture', 'CREATE TABLE "runtime; odd" (id int, mood runtime_mood)')
        query('A', 'view fixture', 'CREATE VIEW "runtime view" AS SELECT * FROM "runtime; odd"')
        query('A', 'function fixture', 'CREATE FUNCTION "runtime function"() RETURNS int LANGUAGE sql AS $$SELECT 7$$')
        count('A', '800 tables exist',
            "SELECT count(*) FROM pg_tables WHERE schemaname=current_schema() AND tablename LIKE 'runtime_extra_%'", [[800]])
        check('A', 'large private reset', 'POST', '/api/dataset/reset', (200,),
              lambda p: p.get('rows_imported') == school_counts,
              token=tokens['A'], data={'dataset_id': 'school'})
        count('A', 'reset removed large schema',
            "SELECT count(*) FROM pg_tables WHERE schemaname=current_schema() AND tablename LIKE 'runtime_extra_%'", [[0]])
        count('A', 'same session can read reset data', 'SELECT count(*) FROM students', [[50]])
        count('B', 'other tenant survived reset', 'SELECT id FROM runtime_keep', [[17]])
        count('B', 'shared survived reset', 'SELECT count(*) FROM sample_school.students', [[50]])

        timeout = lambda p: p.get('code') == '57014'
        query('A', 'read timeout', 'SELECT pg_sleep(12)', timeout, (408,))
        query('A', 'timeout planning fixture',
            "CREATE FUNCTION runtime_unlimit() RETURNS text LANGUAGE sql IMMUTABLE AS $$SELECT set_config('statement_timeout','0',false)$$")
        query('A', 'planning cannot disable read timeout', 'SELECT runtime_unlimit(), pg_sleep(12)', timeout, (408,))
        query('A', 'write timeout fixture', 'CREATE TABLE runtime_slow (value text)')
        query('A', 'planning cannot disable write timeout',
            'INSERT INTO runtime_slow SELECT runtime_unlimit() || (SELECT pg_sleep(12))::text', timeout, (408,))
        count('A', 'timed out write rolled back', 'SELECT count(*) FROM runtime_slow', [[0]])
        count('A', 'query recovers after timeout', 'SELECT 1', [[1]])
        count('B', 'other tenant still intact', 'SELECT id FROM runtime_keep', [[17]])
    except Failed:
        pass  # The failed check is already recorded; no raw response or SQL error output.
    except Exception:
        record('incomplete acceptance', 'BLOCKED', reason='Runtime/preflight unavailable; raw details omitted')
    finally:
        for actor in ('A', 'B'):
            if actor in candidates and actor not in owned:
                record(f'{actor}: owner inspection required', 'BLOCKED', reason='Unconfirmed fixture preserved')
            if actor not in owned:
                continue
            try:
                check(actor, 'cleanup confirmed fixture', 'DELETE', '/session', (200, 404), token=tokens[actor])
                check(actor, 'cleanup absence', 'GET', '/session', (404,), token=tokens[actor])
            except Exception:
                record(f'{actor}: cleanup not confirmed', 'BLOCKED', reason='Owner inspection required')
    summary = 'FAIL' if any(row['status'] == 'FAIL' for row in results) else (
        'BLOCKED' if any(row['status'] == 'BLOCKED' for row in results) else 'PASS')
    print(json.dumps({'runtime_acceptance': summary}))
    return results


def main(argv=None, env=None):
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', action='store_true')
    parser.add_argument('--base-url', required=True)
    parser.add_argument('--deployment-revision', required=True)
    args = parser.parse_args(argv)
    try:
        url = urlsplit(args.base_url)
        valid = (url.scheme == 'https' or (url.scheme == 'http' and url.hostname in ('127.0.0.1', 'localhost')))
        valid &= bool(url.hostname) and not (url.username or url.password or url.query or url.fragment)
        _ = url.port
    except ValueError:
        valid = False
    if not args.run or not valid or not re.fullmatch('[a-fA-F0-9]{40}', args.deployment_revision):
        parser.error('Explicit run, HTTPS API URL and full deployed revision required')
    if any(not env.get(f'RUNTIME_{actor}_{key}') for actor in ('A', 'B') for key in ('EMAIL', 'PASSWORD')):
        parser.error('Set two dedicated empty account credentials in environment')
    results = run(args.base_url.rstrip('/'), {actor: (env[f'RUNTIME_{actor}_EMAIL'], env[f'RUNTIME_{actor}_PASSWORD'])
                  for actor in ('A', 'B')}, args.deployment_revision)
    return 1 if any(row['status'] == 'FAIL' for row in results) else (
        2 if any(row['status'] == 'BLOCKED' for row in results) else 0)


if __name__ == '__main__':
    raise SystemExit(main())
