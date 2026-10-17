"""Owner-run acceptance of shared samples and private copies using two disposable accounts.

Requires --run, --base-url, --deployment-revision and SHARED_A_EMAIL/PASSWORD,
SHARED_B_EMAIL/PASSWORD environment variables. Both accounts must be dedicated and empty.
Never executes writes or DDL against shared samples: checks counts and effective privileges.
Imports/modifies/resets only A's newly created private playground, then tears down both fixtures.
The revision is operator-reported, not independently verified by this runner. No AWS SDK.
"""

import argparse
import json
import os
import re
import sys
from urllib.parse import urlsplit

from lambdas.dataset import catalog
from tests import run_live_e2e as api
from tests.fixture_guard import SQL as EMPTY_PRIVATE_SQL, empty_rows


def shared_sql(dataset_id, table):
    schema, name = f"sample_{dataset_id}", table["name"]
    relation = f"{schema}.{name}"  # Names come only from validated packaged manifests.
    return f"""SELECT count(*),
        has_table_privilege(current_user, '{relation}', 'SELECT'),
        (has_table_privilege(current_user, '{relation}', 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
         OR has_any_column_privilege(current_user, '{relation}', 'INSERT,UPDATE,REFERENCES')),
        pg_has_role(current_user, (SELECT relowner FROM pg_class WHERE oid = '{relation}'::regclass), 'MEMBER'),
        has_schema_privilege(current_user, '{schema}', 'USAGE'),
        has_schema_privilege(current_user, '{schema}', 'CREATE'),
        pg_has_role(current_user, (SELECT nspowner FROM pg_namespace WHERE nspname = '{schema}'), 'MEMBER')
        FROM {relation}"""


def run(base_url, accounts, revision):
    results, tokens, identities, uids, created = [], {}, set(), {}, {}
    candidates = set()
    failed = False
    datasets = [catalog.get_dataset(name) for name in ('school', 'shop', 'company')]
    expected_names = {f"sample_{d['dataset_id']}.{t['name']}" for d in datasets for t in d['tables']}
    print(json.dumps({"operator_reported_revision": revision, "api_base": base_url}))

    def check(actor, step, method, path, statuses, **kwargs):
        return api.check(f"{actor}: {step}", base_url, method, path, statuses, results=results, **kwargs)

    def query(actor, step, sql, expected_rows):
        return check(actor, step, 'POST', '/api/query/execute', {200}, token=tokens[actor], data={"sql": sql},
                     predicate=lambda body: body.get('rows') == expected_rows)

    try:
        if set(accounts) != {'A', 'B'} or len({email.strip().lower() for email, _ in accounts.values()}) != 2:
            raise api.CheckFailed('Two distinct dedicated accounts are required')
        # Preflight BOTH accounts before creating any fixture; a busy session is not empty.
        for actor in ('A', 'B'):
            email, password = accounts[actor]
            login = check(actor, 'login', 'POST', '/auth/login', {200}, data={"email": email, "password": password},
                predicate=lambda body: isinstance(body.get('token'), str) and bool(body['token'])
                and isinstance(body.get('user_id'), str) and bool(re.fullmatch(r'[0-9a-f]{12}', body['user_id']))
                and body['user_id'] not in identities)
            tokens[actor] = login['token']
            uids[actor] = login['user_id']
            identities.add(login['user_id'])
            check(actor, 'empty starting session', 'GET', '/session', {404}, token=tokens[actor])

        for actor in ('A', 'B'):
            candidates.add(actor)  # A lost response does not prove that nothing was created.
            session = check(actor, 'create fixture', 'POST', '/session', {201}, token=tokens[actor],
                            predicate=lambda body: body.get('user_id') == uids[actor]
                            and body.get('schema_name') == f'user_{uids[actor]}')
            uid = session['user_id']
            def metadata_ok(body):
                tables = body.get('tables')
                if not isinstance(tables, list) or any(not isinstance(table, dict) or table.get('read_only') is not True for table in tables):
                    # Dangling pre-existing tables can survive a 404 session record.
                    print(f'{actor}: private tables found; preserved for owner inspection', file=sys.stderr)
                    return False
                if body.get('user_id') != uid or body.get('schema') != f'user_{uid}':
                    return False
                return len(tables) == len(expected_names) and {table.get('name') for table in tables} == expected_names
            try:
                check(actor, 'shared metadata', 'GET', '/api/schema/metadata', {200}, token=tokens[actor], predicate=metadata_ok)
                # Metadata omits enums/functions and objects owned elsewhere.
                query(actor, 'empty private object footprint', EMPTY_PRIVATE_SQL, empty_rows(uid))
            except api.CheckFailed:
                if actor not in created:
                    print(f'{actor}: cannot confirm fixture ownership; owner must inspect session', file=sys.stderr)
                raise
            created[actor] = tokens[actor]
            query(actor, 'private identity and role flags',
                "SELECT current_schema(), current_user, rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname = current_user",
                [[f'user_{uid}', f'r_{uid}', False, False, False]])
            for dataset in datasets:
                for table in dataset['tables']:
                    query(actor, f"shared {dataset['dataset_id']}.{table['name']} count/permissions",
                          shared_sql(dataset['dataset_id'], table),
                          [[table['rows'], True, False, False, True, False, False]])

        counts = {table['name']: table['rows'] for table in datasets[0]['tables']}
        check('A', 'private import', 'POST', '/datasets/import', {200}, token=tokens['A'], data={"dataset_id": "school"},
              predicate=lambda body: body.get('rows_imported') == counts)
        check('A', 'private modify', 'POST', '/api/query/execute', {200}, token=tokens['A'],
              data={"sql": "DELETE FROM enrollments WHERE enrollment_id = 1"},
              predicate=lambda body: body.get('rows_affected') == 1)
        query('B', 'shared survives A modify', 'SELECT count(*) FROM sample_school.enrollments', [[counts['enrollments']]])
        check('A', 'private reset', 'POST', '/api/dataset/reset', {200}, token=tokens['A'], data={"dataset_id": "school"},
              predicate=lambda body: body.get('rows_imported') == counts)
        query('A', 'private restored', 'SELECT count(*) FROM enrollments', [[counts['enrollments']]])
        query('B', 'shared survives A reset', 'SELECT count(*) FROM sample_school.students', [[counts['students']]])
    except api.CheckFailed as exc:
        failed = True
        print(f'CHECK FAILED: {exc}', file=sys.stderr)
    finally:
        for actor in sorted(candidates - set(created)):
            print(f'{actor}: unconfirmed fixture preserved; owner must inspect session', file=sys.stderr)
        for actor, token in created.items():
            try:
                check(actor, 'cleanup owned fixture', 'DELETE', '/session', {200}, token=token)
                check(actor, 'fixture absent', 'GET', '/session', {404}, token=token)
            except api.CheckFailed as exc:
                failed = True
                print(f'CLEANUP INCOMPLETE: {exc}', file=sys.stderr)
    print(json.dumps({"pass": not failed, "checks": len(results), "operator_reported_revision": revision}))
    return 1 if failed else 0


def main(argv=None, env=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', action='store_true')
    parser.add_argument('--base-url', required=True)
    parser.add_argument('--deployment-revision', required=True)
    args = parser.parse_args(argv)
    url = urlsplit(args.base_url)
    if not args.run:
        parser.error('--run confirms use of two dedicated disposable empty accounts')
    if url.username or url.password or url.query or url.fragment or not url.hostname or (
            url.scheme != 'https' and not (url.scheme == 'http' and url.hostname in ('127.0.0.1', 'localhost'))):
        parser.error('Use an HTTPS API base (HTTP permitted only for loopback), without credentials/query/fragment')
    if not re.fullmatch(r'[0-9a-fA-F]{40}', args.deployment_revision):
        parser.error('--deployment-revision must be a full commit SHA reported by the operator')
    env = os.environ if env is None else env
    keys = ('SHARED_A_EMAIL', 'SHARED_A_PASSWORD', 'SHARED_B_EMAIL', 'SHARED_B_PASSWORD')
    if any(not env.get(key) for key in keys):
        parser.error('Set SHARED_A_EMAIL/PASSWORD and SHARED_B_EMAIL/PASSWORD in the environment')
    accounts = {actor: (env[f'SHARED_{actor}_EMAIL'], env[f'SHARED_{actor}_PASSWORD']) for actor in ('A', 'B')}
    return run(args.base_url.rstrip('/'), accounts, args.deployment_revision)


if __name__ == '__main__':
    raise SystemExit(main())
