"""TLS positive/negative controls and safe output; no AWS connections."""

import io
import os
import ssl
import struct
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from tests import run_rds_tls_acceptance as tls


CA = str(Path(__file__).resolve().parents[1] / 'lambdas/shared/rds-us-east-1-bundle.pem')


def verification_error(code):
    error = ssl.SSLCertVerificationError('synthetic verification failure')
    error.verify_code = code
    return error


def exercise(flaw=None):
    def handshake(host, port, context, name=None):
        if flaw == 'trusted_bad':
            raise verification_error(20)
        if name == 'certificate-negative-control.invalid' and flaw != 'hostname_off':
            raise verification_error(62)
        if context.cert_store_stats()['x509_ca'] == 0 and flaw != 'trust_off':
            if flaw == 'network_failure':
                raise OSError('password-secret raw endpoint')
            raise verification_error(20)
        return {'version': 'TLSv1.3', 'cipher': 'TLS_AES_256_GCM_SHA384', 'peer_sha256': 'a' * 64}

    conn = Mock()
    conn.run.return_value = [[flaw != 'plaintext', 'TLSv1.3', 'TLS_AES_256_GCM_SHA384']]
    connector = Mock(return_value=conn)
    output = io.StringIO()
    with patch.dict(os.environ, {'DB_SSL_CA_FILE': 'original-profile'}), redirect_stdout(output):
        rows = tls.run('localhost', 5432, 'postgres', 'fixture-user', 'password-secret', CA, 'a' * 40,
                       handshaker=handshake, connector=connector)
        restored = os.environ['DB_SSL_CA_FILE']
    return rows, connector, conn, output.getvalue(), restored


class TlsTests(unittest.TestCase):
    def test_trusted_verified_and_authenticated_connection_pass(self):
        rows, connector, conn, output, restored = exercise()
        self.assertEqual([row['status'] for row in rows], ['PASS'] * 4)
        self.assertIn('"rds_tls_acceptance": "PASS"', output)
        self.assertNotIn('password-secret', output)
        self.assertNotIn('fixture-user', output)
        conn.run.assert_called_once_with('SELECT ssl, version, cipher FROM pg_stat_ssl WHERE pid = pg_backend_pid()')
        conn.close.assert_called_once()
        self.assertEqual(restored, 'original-profile')
        self.assertEqual(connector.call_args.kwargs['host'], 'localhost')

    def test_hostname_and_trust_disabled_are_detected(self):
        for flaw, step in (('hostname_off', 'wrong hostname rejected'), ('trust_off', 'untrusted CA rejected')):
            with self.subTest(flaw=flaw):
                rows, _, _, output, _ = exercise(flaw)
                self.assertEqual(next(row for row in rows if row['step'] == step)['status'], 'FAIL')
                self.assertIn('"rds_tls_acceptance": "FAIL"', output)

    def test_positive_certificate_failure_stops_before_authentication(self):
        rows, connector, _, output, _ = exercise('trusted_bad')
        self.assertEqual(rows[-1]['status'], 'FAIL')
        connector.assert_not_called()
        self.assertNotIn('password-secret', output)

    def test_negative_network_error_is_blocked_not_pass(self):
        rows, _, _, output, _ = exercise('network_failure')
        self.assertEqual(next(row for row in rows if row['step'] == 'untrusted CA rejected')['status'], 'BLOCKED')
        self.assertIn('"rds_tls_acceptance": "BLOCKED"', output)
        self.assertNotIn('password-secret', output)

    def test_driver_plaintext_fails_and_closes_connection(self):
        rows, _, conn, output, _ = exercise('plaintext')
        self.assertEqual(rows[-1]['status'], 'FAIL')
        conn.close.assert_called_once()
        self.assertIn('"rds_tls_acceptance": "FAIL"', output)

    def test_ssl_refusal_has_no_plaintext_fallback(self):
        raw = Mock()
        raw.recv.return_value = b'N'
        socket_context = Mock()
        socket_context.__enter__ = Mock(return_value=raw)
        socket_context.__exit__ = Mock(return_value=False)
        context = ssl.create_default_context(cafile=CA)
        with patch.object(tls.socket, 'create_connection', return_value=socket_context), self.assertRaises(tls.Blocked):
            tls.handshake('localhost', 5432, context)
        raw.sendall.assert_called_once_with(struct.pack('!II', 8, 80877103))
        raw.recv.assert_called_once_with(1)

    def test_insecure_context_blocked_before_network(self):
        context = ssl.create_default_context()
        context.check_hostname = False
        with patch.object(tls.socket, 'create_connection') as connect, self.assertRaises(tls.Blocked):
            tls.handshake('localhost', 5432, context)
        connect.assert_not_called()

    def test_cli_requires_explicit_run_and_credentials_before_network(self):
        args = ['--run', '--host', 'localhost', '--database', 'postgres', '--ca-file', CA,
                '--deployment-revision', 'a' * 40]
        for argv, env in ((args[1:], {}), (args, {}), (args + ['--port', '0'],
                         {'TLS_DB_USER': 'fixture-user', 'TLS_DB_PASSWORD': 'password-secret'})):
            with self.subTest(argv=argv), patch.object(tls, 'run') as run, redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                tls.main(argv, env)
            run.assert_not_called()


if __name__ == '__main__':
    unittest.main()
