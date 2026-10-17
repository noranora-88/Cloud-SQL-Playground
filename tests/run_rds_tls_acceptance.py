"""Owner-run PostgreSQL TLS checks from an approved host with database reachability.

No AWS SDK calls or database writes. Trusted chain + hostname handshake, wrong
hostname and empty-trust negative controls, then a read-only pg_stat_ssl query
through the application's db.connect. TLS_DB_USER/PASSWORD are environment-only.
This tests the supplied client profile; actual Lambda environment/package SHA
must still be independently reported by Person 1. Never disable verification.
"""

import argparse
import hashlib
import json
import os
import re
import socket
import ssl
import struct
from contextlib import contextmanager


class Blocked(Exception):
    pass


def handshake(host, port, context, server_hostname=None):
    if not context.check_hostname or context.verify_mode != ssl.CERT_REQUIRED:
        raise Blocked('Certificate and hostname verification required')
    with socket.create_connection((host, port), timeout=12) as raw:
        raw.sendall(struct.pack('!II', 8, 80877103))  # PostgreSQL SSLRequest.
        if raw.recv(1) != b'S':  # Read exactly one byte before handing the socket to TLS.
            raise Blocked('Server did not offer PostgreSQL TLS; no plaintext fallback')
        with context.wrap_socket(raw, server_hostname=server_hostname or host) as secured:
            return {'version': secured.version(), 'cipher': secured.cipher()[0],
                    'peer_sha256': hashlib.sha256(secured.getpeercert(binary_form=True)).hexdigest()}


@contextmanager
def ca_environment(cafile):
    old = os.environ.get('DB_SSL_CA_FILE')
    os.environ['DB_SSL_CA_FILE'] = os.path.abspath(cafile)
    try:
        yield
    finally:
        if old is None:
            os.environ.pop('DB_SSL_CA_FILE', None)
        else:
            os.environ['DB_SSL_CA_FILE'] = old


def run(host, port, database, user, password, cafile, revision, *, handshaker=handshake, connector=None):
    results = []

    def record(step, status, **evidence):
        row = {'step': step, 'status': status, **evidence}
        results.append(row)
        print(json.dumps(row))

    try:
        with open(cafile, 'rb') as source:
            ca_bytes = source.read(1_048_577)
        if not ca_bytes or len(ca_bytes) > 1_048_576:
            raise Blocked('CA file missing or exceeds size limit')
        context = ssl.create_default_context(cafile=cafile)
        print(json.dumps({'operator_reported_revision': revision, 'host': host, 'port': port,
            'ca_sha256': hashlib.sha256(ca_bytes).hexdigest(),
            'scope': 'supplied client TLS profile; deployed Lambda configuration still owner-verified'}))
        details = handshaker(host, port, context)
        good = details.get('version') in ('TLSv1.2', 'TLSv1.3')
        record('trusted chain and hostname', 'PASS' if good else 'FAIL', **details)
        if not good:
            raise Blocked('Trusted TLS positive control failed')

        for step, negative, name, codes in (
            ('wrong hostname rejected', ssl.create_default_context(cafile=cafile),
             'certificate-negative-control.invalid', (62, 64)),
            ('untrusted CA rejected', ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT), host, (18, 19, 20, 21)),
        ):
            try:
                handshaker(host, port, negative, name)
            except ssl.SSLCertVerificationError as exc:
                record(step, 'PASS' if exc.verify_code in codes else 'FAIL', verify_code=exc.verify_code)
            except (OSError, Blocked):
                record(step, 'BLOCKED', reason='No certificate-verification failure evidence')
            else:
                record(step, 'FAIL', reason='Invalid certificate identity/trust was accepted')

        if connector is None:
            from lambdas.shared.db import connect
            connector = connect
        # This is local process configuration, not an AWS environment update.
        with ca_environment(cafile):
            connection = connector(user, password, host=host, port=port, database=database)
            try:
                rows = connection.run('SELECT ssl, version, cipher FROM pg_stat_ssl WHERE pid = pg_backend_pid()')
                valid = (len(rows) == 1 and len(rows[0]) == 3 and rows[0][0] is True
                         and rows[0][1] in ('TLSv1.2', 'TLSv1.3'))
                record('application driver authenticated TLS', 'PASS' if valid else 'FAIL',
                       ssl_confirmed=valid, version=rows[0][1] if valid else None)
            finally:
                connection.close()
    except ssl.SSLCertVerificationError:
        record('trusted TLS control', 'FAIL', reason='Supplied trusted profile rejected certificate')
    except Exception:
        record('incomplete acceptance', 'BLOCKED', reason='TLS/database control unavailable; raw details omitted')
    summary = 'FAIL' if any(row['status'] == 'FAIL' for row in results) else (
        'BLOCKED' if any(row['status'] == 'BLOCKED' for row in results) else 'PASS')
    print(json.dumps({'rds_tls_acceptance': summary}))
    return results


def main(argv=None, env=None):
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', action='store_true')
    parser.add_argument('--host', required=True)
    parser.add_argument('--port', type=int, default=5432)
    parser.add_argument('--database', required=True)
    parser.add_argument('--ca-file', required=True)
    parser.add_argument('--deployment-revision', required=True)
    args = parser.parse_args(argv)
    if (not args.run or not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?', args.host)
            or not 1 <= args.port <= 65535 or not re.fullmatch('[a-fA-F0-9]{40}', args.deployment_revision)):
        parser.error('Explicit run, hostname, valid port and full deployed SHA required')
    if not env.get('TLS_DB_USER') or not env.get('TLS_DB_PASSWORD'):
        parser.error('Set TLS_DB_USER and TLS_DB_PASSWORD in environment')
    results = run(args.host, args.port, args.database, env['TLS_DB_USER'], env['TLS_DB_PASSWORD'], args.ca_file,
                  args.deployment_revision)
    return 1 if any(row['status'] == 'FAIL' for row in results) else (
        2 if any(row['status'] == 'BLOCKED' for row in results) else 0)


if __name__ == '__main__':
    raise SystemExit(main())
