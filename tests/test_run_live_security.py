"""Behavior tests for tests/run_live_security.py against an in-process fake API.

The fake server follows docs/api.md. Each flaw switches on one realistic
vulnerability so the runner can be shown to fail when the API is unsafe, not just
to pass when it is safe.
"""

import base64
import hashlib
import hmac
import io
import json
import re
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from tests import run_live_security as sec

SECRET = b"fake-server-signing-key"
ACCOUNTS = {
    "a@test.example": ("pw-A-secret", "aaaaaaaaaaaa"),
    "b@test.example": ("pw-B-secret", "bbbbbbbbbbbb"),
}


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def mint(uid, email, exp_offset=7200, key=SECRET):
    now = int(time.time())
    head = b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = b64(json.dumps({"sub": uid, "email": email, "role": "student",
                           "iat": now, "exp": now + exp_offset}).encode())
    sig = b64(hmac.new(key, f"{head}.{body}".encode(), hashlib.sha256).digest())
    return f"{head}.{body}.{sig}"


class FakeApi:
    def __init__(self, flaws=(), sessions=None):
        self.flaws = set(flaws)
        self.sessions = {} if sessions is None else sessions  # uid -> {table: [values]}
        self.calls = []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, status, payload):
                raw = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("apigw-requestid", f"req-{len(owner.calls)}")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def handle_any(self):
                parsed = urlparse(self.path)
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length) or b"{}") if length else {}
                owner.calls.append((self.command, parsed.path))
                status, payload = owner.route(
                    self.command, parsed.path, parse_qs(parsed.query), dict(self.headers), body)
                self.reply(status, payload)

            do_GET = do_POST = do_DELETE = handle_any

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    # --- behavior -------------------------------------------------------
    def identity(self, headers):
        auth = {k.lower(): v for k, v in headers.items()}.get("authorization", "")
        if not auth.lower().startswith("bearer "):
            return None, (401, {"message": "Unauthorized"})
        token = auth[7:].strip()
        denied = (403, {"message": "Forbidden"})
        try:
            head_b, body_b, sig = token.split(".")
            head = json.loads(unb64(head_b))
            claims = json.loads(unb64(body_b))
        except Exception:
            return None, denied
        if head.get("alg") == "none":
            return (claims.get("sub"), None) if "accept_alg_none" in self.flaws else (None, denied)
        expected = b64(hmac.new(SECRET, f"{head_b}.{body_b}".encode(), hashlib.sha256).digest())
        if "accept_wrong_key" not in self.flaws and not hmac.compare_digest(sig, expected):
            return None, denied
        if "accept_expired" not in self.flaws and claims.get("exp", 0) < time.time():
            return None, denied
        return claims.get("sub"), None

    def route(self, method, path, query, headers, body):
        if path == "/auth/login":
            email, password = body.get("email"), body.get("password")
            known = ACCOUNTS.get(email)
            if known and known[0] == password:
                return 200, {"token": mint(known[1], email), "user_id": known[1], "role": "student"}
            message = "Incorrect email or password"
            if "leak_login_diff" in self.flaws and not known:
                message = "No account for that email"
            return 401, {"error": {"code": "UNAUTHORIZED", "message": message}}
        if path == "/upload-url":
            uid, denial = self.identity(headers)
            if denial and "upload_without_auth" not in self.flaws:
                return 401, {"error": "Unauthorized"}
            return 200, {"upload_url": "https://s3.example/presigned", "s3_key": "uploads/x"}
        uid, denial = self.identity(headers)
        if denial:
            return denial
        lower = {k.lower(): v for k, v in headers.items()}
        if "trust_header_user" in self.flaws:
            uid = lower.get("x-user-id") or (query.get("user_id") or [None])[0] or body.get("user_id") or uid
        if "query_trusts_body_user" in self.flaws and path == "/api/query/execute":
            uid = body.get("user_id") or uid
        if path == "/session":
            if method == "GET":
                if uid in self.sessions:
                    return 200, {"status": "ACTIVE", "user_id": uid, "schema_name": "workspace"}
                return 404, {"error": "No active playground found"}
            if method == "POST":
                self.sessions[uid] = {}
                return 201, {"status": "ACTIVE", "user_id": uid, "schema_name": "workspace"}
            if method == "DELETE":
                if 'cleanup_failure' in self.flaws:
                    return 500, {'error': 'failure'}
                self.sessions.pop(uid, None)
                return 200, {"status": "DELETED", "actions": ["schema_dropped"]}
        if path == "/api/schema/metadata":
            return 200, {"schema": "workspace", "user_id": uid, "tables": []}
        if path == "/api/query/execute":
            return self.execute(uid, body.get("sql", ""))
        return 404, {"error": "not found"}

    def execute(self, uid, sql):
        text = sql.strip()
        if 'pg_shdepend' in text:
            footprint = (0, 0, 2, 1) if 'old_enum' in self.flaws else (0, 0, 0, 0)
            return 200, {'rows': [['workspace', f'stu_{uid}', False, False, False, *footprint]]}
        if re.search(r"\b(ALTER\s+(ROLE|USER)|GRANT|CREATE\s+ROLE|SET\s+ROLE)\b", text, re.I) \
                and "allow_alter_user" not in self.flaws:
            return 403, {"status": "error", "error": "Security check failed: Operation not permitted in playground sandbox"}
        if re.search(r"\bDROP\s+DATABASE\b", text, re.I) and "no_block_drop_db" not in self.flaws:
            return 403, {"status": "error", "error": "Security check failed: Operation not permitted in playground sandbox"}
        if ";" in text.rstrip(";") and "allow_multi" not in self.flaws:
            return 400, {"status": "error", "code": "42601",
                         "error": "cannot insert multiple commands into a prepared statement"}
        if re.match(r"(?i)SELEC\s", text):
            return 400, {"status": "error", "code": "42601", "error": 'syntax error at or near "SELEC"'}
        tables = self.sessions.setdefault(uid, {})
        if re.match(r"(?i)CREATE TABLE sec_marker", text):
            tables["sec_marker"] = []
            return 200, {"status": "success", "rows": [], "columns": []}
        match = re.match(r"(?i)INSERT INTO sec_marker VALUES \('(\w+)'\)", text)
        if match:
            tables.setdefault("sec_marker", []).append(match.group(1))
            return 200, {"status": "success", "rows": [], "columns": []}
        if re.match(r"(?i)SELECT v FROM sec_marker", text):
            return 200, {"status": "success", "rows": [[v] for v in tables.get("sec_marker", [])]}
        if re.match(r"(?i)SELECT current_schema\(\)", text):
            return 200, {"status": "success", "rows": [["workspace"]]}
        if re.match(r"(?i)SELECT current_database\(\), current_user", text):
            return 200, {"status": "success", "rows": [[f"stu_{uid}", f"stu_{uid}"]]}
        if re.match(r"(?i)SELECT current_database\(\)", text):
            return 200, {"status": "success", "rows": [[f"stu_{uid}"]]}
        match = re.match(r"(?i)COMMENT ON TABLE sec_marker IS 'sec_owner_([0-9a-f]{12})'", text)
        if match:
            tables["label"] = match.group(1)
            return 200, {"status": "success", "rows": [], "columns": []}
        match = re.match(r"(?i)SELECT count\(\*\) FROM pg_description WHERE description = 'sec_owner_([0-9a-f]{12})'", text)
        if match:
            owner = match.group(1)
            visible = owner == uid or "cross_read" in self.flaws
            return 200, {"status": "success", "rows": [[1 if visible and owner in self.sessions else 0]]}
        if re.match(r"(?i)SELECT v FROM stu_([0-9a-f]{12})\.workspace\.sec_marker", text):
            return 400, {"status": "error", "code": "0A000", "error": "cross-database references are not implemented"}
        if re.match(r"(?i)CREATE FUNCTION sec_unlimit", text):
            return 200, {"status": "success", "rows": [], "columns": []}
        if "sec_unlimit()" in text and "timeout_resettable" in self.flaws:
            return 200, {"status": "success", "rows": []}
        if "sec_unlimit()" in text or re.match(r"(?i)SELECT pg_sleep", text):
            return 408, {"status": "error", "code": "57014", "error": "Query execution cancelled: 10s statement timeout exceeded"}
        if re.match(r"(?i)(DROP|ALTER) SCHEMA public|CREATE TABLE public\.", text):
            if "public_droppable" in self.flaws:
                return 200, {"status": "success", "rows": []}
            if "public_guard_only" in self.flaws:
                return 403, {"status": "error", "error": "Security check failed: Operation not permitted in playground sandbox"}
            if "public_syntax_400" in self.flaws:
                return 400, {"status": "error", "code": "42601", "error": "syntax error"}
            return 400, {"status": "error", "code": "42501", "error": "must be owner of schema public"}
        if re.match(r"(?i)SET/\*\*/ROLE|SET SESSION AUTHORIZATION", text):
            if "role_switch_allowed" in self.flaws:
                return 200, {"status": "success", "rows": []}
            if "role_switch_guard_only" in self.flaws:
                return 403, {"status": "error", "error": "Security check failed: Operation not permitted in playground sandbox"}
            return 400, {"status": "error", "code": "42501", "error": "permission denied to set role"}
        if re.match(r"(?i)SELECT count\(\*\) FROM pg_namespace WHERE nspname = 'public'", text):
            return 200, {"status": "success", "rows": [[0 if "public_gone" in self.flaws else 1]]}
        if re.match(r"(?i)SELECT 1", text):
            return 200, {"status": "success", "rows": [[1]]}
        return 400, {"status": "error", "code": "42601", "error": "unsupported by fake"}


def run(flaws=(), sessions=None, **options):
    api = FakeApi(flaws, sessions)
    try:
        buffer = io.StringIO()
        accounts = {"A": ("a@test.example", "pw-A-secret"), "B": ("b@test.example", "pw-B-secret")}
        if "expired_token" in options:
            options["expired_token"] = mint("aaaaaaaaaaaa", "a@test.example", exp_offset=-60)
        with redirect_stdout(buffer):
            results = sec.run_security_checks(api.url, accounts, **options)
        return api, {r["case"]: r for r in results}, buffer.getvalue()
    finally:
        api.close()


class TestSecureApi(unittest.TestCase):
    def test_secure_api_passes_every_case_that_ran_and_cleans_up(self):
        api, results, _ = run(expired_token=True)
        failed = {c: r["detail"] for c, r in results.items() if r["status"] == "FAIL"}
        self.assertEqual(failed, {})
        for case in ("SEC-01", "SEC-02", "SEC-03", "SEC-04", "SEC-05", "SEC-06", "SEC-07",
                     "ISO-01", "ISO-02", "ISO-03", "DM-04", "DM-05", "Q-01", "Q-02"):
            self.assertEqual(results[case]["status"], "PASS", case)
        self.assertEqual(api.sessions, {})  # both disposable sessions removed

    def test_optional_cases_are_blocked_not_passed_when_not_enabled(self):
        _, results, _ = run()
        self.assertEqual(results["SEC-03"]["status"], "BLOCKED")  # no expired token supplied
        self.assertEqual(results["DM-06"]["status"], "BLOCKED")   # destructive, needs explicit approval


class TestVulnerableApiIsCaught(unittest.TestCase):
    def assert_fails(self, flaw, case, **options):
        _, results, _ = run({flaw}, **options)
        self.assertEqual(results[case]["status"], "FAIL", f"{flaw} should fail {case}: {results[case]}")

    def test_alg_none_token_accepted(self):
        self.assert_fails("accept_alg_none", "SEC-05")

    def test_token_signed_with_other_key_accepted(self):
        self.assert_fails("accept_wrong_key", "SEC-04")

    def test_expired_token_accepted(self):
        self.assert_fails("accept_expired", "SEC-03", expired_token=True)

    def test_login_reveals_whether_email_exists(self):
        self.assert_fails("leak_login_diff", "SEC-06")

    def test_upload_url_without_token(self):
        self.assert_fails("upload_without_auth", "SEC-07")

    def test_client_supplied_user_id_switches_identity(self):
        self.assert_fails("trust_header_user", "ISO-01")

    def test_query_that_runs_as_the_user_id_in_its_body_is_caught(self):
        # Only the query endpoint trusts the body; /session and metadata stay correct, and every
        # tenant's schema is called workspace, so only the database and role reveal the switch.
        self.assert_fails("query_trusts_body_user", "ISO-01")

    def test_cross_tenant_read_and_write(self):
        self.assert_fails("cross_read", "ISO-02")

    def test_drop_database_not_blocked(self):
        self.assert_fails("no_block_drop_db", "DM-05")

    def test_multiple_statements_accepted(self):
        self.assert_fails("allow_multi", "Q-01")

    def test_alter_user_accepted(self):
        self.assert_fails("allow_alter_user", "Q-02")

    def test_time_limit_removed_by_a_function_that_runs_during_planning(self):
        self.assert_fails("timeout_resettable", "Q-04", include_timeout=True)


class TestOptionalCases(unittest.TestCase):
    def test_statement_timeout_case_runs_only_when_enabled(self):
        _, off, _ = run()
        _, on, _ = run(include_timeout=True)
        for case in ("Q-03", "Q-04"):
            self.assertEqual(off[case]["status"], "BLOCKED", case)
            self.assertEqual(on[case]["status"], "PASS", case)

    def test_public_schema_drop_needs_explicit_approval_and_detects_exposure(self):
        _, blocked, _ = run()
        _, safe, _ = run(public_schema_approved=True)
        _, exposed, _ = run({"public_droppable"}, public_schema_approved=True)
        self.assertEqual(blocked["DM-06"]["status"], "BLOCKED")
        self.assertEqual(safe["DM-06"]["status"], "PASS")
        self.assertEqual(exposed["DM-06"]["status"], "FAIL")

    def test_public_schema_denial_must_come_from_database_privileges(self):
        for flaw in ("public_guard_only", "public_syntax_400"):
            _, results, _ = run({flaw}, public_schema_approved=True)
            self.assertEqual(results["DM-06"]["status"], "FAIL", flaw)
            self.assertIn("not proven", results["DM-06"]["detail"])
        _, results, _ = run({"public_gone"}, public_schema_approved=True)
        self.assertEqual(results["DM-06"]["status"], "FAIL")
        self.assertIn("may be damaged", results["DM-06"]["detail"])

    def test_role_switch_denial_must_come_from_database_privileges(self):
        _, safe, _ = run()
        self.assertEqual(safe["DM-07"]["status"], "PASS")
        for flaw in ("role_switch_allowed", "role_switch_guard_only"):
            _, results, _ = run({flaw})
            self.assertEqual(results["DM-07"]["status"], "FAIL", flaw)


class TestClassifyRejection(unittest.TestCase):
    def test_layers_are_told_apart(self):
        self.assertEqual(sec.classify_rejection(400, {"code": "42501"}), "db-privilege")
        guard = {"status": "error", "error": "Security check failed: Operation not permitted in playground sandbox"}
        self.assertEqual(sec.classify_rejection(403, guard), "guard")
        self.assertEqual(sec.classify_rejection(403, {"message": "Forbidden"}), "other")
        self.assertEqual(sec.classify_rejection(403, {**guard, "code": "42501"}), "other")
        self.assertEqual(sec.classify_rejection(400, {"code": "42601"}), "other")
        self.assertEqual(sec.classify_rejection(408, {"code": "57014"}), "other")
        self.assertEqual(sec.classify_rejection(200, {}), "accepted")

    def test_verdict_needs_every_attempt_to_be_a_privilege_denial(self):
        denied = (400, {"code": "42501"})
        self.assertTrue(sec.privilege_boundary_verdict([("a", *denied), ("b", *denied)])[0])
        self.assertFalse(sec.privilege_boundary_verdict([("a", *denied), ("b", 403, {"message": "Forbidden"})])[0])
        self.assertFalse(sec.privilege_boundary_verdict([])[0])
        self.assertIn("layer guard", sec.privilege_boundary_verdict(
            [("b", 403, {"status": "error", "error": "Security check failed: x"})])[1])


class TestSafety(unittest.TestCase):
    def test_non_table_footprint_preserved_without_cleanup(self):
        api, results, output = run({'old_enum'})
        self.assertIn('aaaaaaaaaaaa', api.sessions)
        self.assertNotIn(('DELETE', '/session'), api.calls)
        self.assertEqual(results['CLEANUP-01']['status'], 'BLOCKED')
        self.assertIn('owner inspection required', output)

    def test_failed_cleanup_cannot_be_reported_pass(self):
        api, results, _ = run({'cleanup_failure'})
        self.assertEqual(results['CLEANUP-01']['status'], 'FAIL')
        self.assertTrue(api.sessions)

    def test_cleanup_runs_once_per_remaining_fixture(self):
        api, results, _ = run(expired_token=True)
        self.assertEqual(sum(method == 'DELETE' for method, _ in api.calls), 2)
        self.assertEqual(results['CLEANUP-01']['status'], 'PASS')

    def test_cli_blocked_cases_have_non_success_exit_code(self):
        api = FakeApi()
        env = {'SEC_EMAIL_A': 'a@test.example', 'SEC_PASSWORD_A': 'pw-A-secret',
               'SEC_EMAIL_B': 'b@test.example', 'SEC_PASSWORD_B': 'pw-B-secret'}
        try:
            with redirect_stdout(io.StringIO()):
                code = sec.main(['--run', '--base-url', api.url], env)
            self.assertEqual(code, 2)  # expired token/timeout/public-schema cases were not run
            self.assertEqual(api.sessions, {})
        finally:
            api.close()

    def test_existing_session_stops_the_run_without_touching_it(self):
        existing = {"aaaaaaaaaaaa": {"precious": ["data"]}}
        api, results, _ = run(sessions=existing)
        self.assertNotIn(("POST", "/session"), api.calls)
        self.assertNotIn(("DELETE", "/session"), api.calls)
        self.assertEqual(api.sessions["aaaaaaaaaaaa"], {"precious": ["data"]})
        self.assertEqual(results["PRE-01"]["status"], "BLOCKED")
        self.assertTrue(all(r["status"] in ("BLOCKED",) for c, r in results.items() if c.startswith(("ISO", "Q-", "DM"))))

    def test_output_never_contains_tokens_or_passwords(self):
        _, _, output = run(expired_token=True)
        self.assertNotIn("pw-A-secret", output)
        self.assertNotIn("pw-B-secret", output)
        self.assertNotRegex(output, r"eyJ[A-Za-z0-9_-]{10,}")  # JWT header prefix

    def test_forged_tokens_use_the_victims_claims_but_never_the_server_key(self):
        token = mint("aaaaaaaaaaaa", "a@test.example")
        forged = sec.forge_unsigned(token)
        head, body, signature = forged.split(".")
        self.assertEqual(json.loads(unb64(head))["alg"], "none")
        self.assertEqual(signature, "")
        self.assertEqual(json.loads(unb64(body))["sub"], "aaaaaaaaaaaa")
        wrong = sec.forge_wrong_key(token)
        self.assertNotEqual(wrong.split(".")[2], token.split(".")[2])

    def test_main_needs_run_flag_and_both_accounts(self):
        for argv in ([], ["--base-url", "http://x"], ["--run"]):
            with self.subTest(argv=argv):
                with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                    sec.main(argv, env={})


if __name__ == "__main__":
    unittest.main()
