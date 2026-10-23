"""Black-box security checks for the deployed HTTP API (SEC, ISO, DM and Q cases).

Implements the HTTP-automatable cases of docs/per3-demo-test-plan-2026-10-05-07.md
plus checks for the single-statement guard. It needs two dedicated, empty demo
accounts (A and B) and uses only the standard library. Tokens and passwords are
never printed. Browser cases (BR-*), natural idle expiry (DM-10) and anything
needing database or log access stay manual.

Safety rules the runner enforces:
- It stops (BLOCKED) if either account already has a playground; it never touches
  or deletes a session it did not create.
- Only the sessions it created are deleted afterwards, even when a check fails.
- DROP SCHEMA public (DM-06) runs only with --public-schema-approved.
- DM-06 and DM-07 prove the database privilege boundary: HTTP 400 with SQLSTATE 42501 and nothing else.
  A 403 from the Router's regex guard, any other 400, or a 200 is FAIL, because a regex can be
  bypassed (for example ALTER/**/ROLE) and only database privileges are the real boundary.
- A case that could not run is BLOCKED, never PASS.
"""

import argparse
import base64
import hashlib
import hmac
import json
import os
import random
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
if __package__:
    from tests.fixture_guard import SQL as EMPTY_PRIVATE_SQL, empty_rows
else:  # Preserve direct invocation: python tests/run_live_security.py --run.
    from fixture_guard import SQL as EMPTY_PRIVATE_SQL, empty_rows

DEFAULT_URL = "https://68wnttcz0k.execute-api.us-east-1.amazonaws.com"
DENIED = (401, 403)

CASES = [
    ("PRE-01", "Both accounts start with no playground"),
    ("SEC-01", "No Authorization header is rejected"),
    ("SEC-02", "Garbage and malformed bearer tokens are rejected"),
    ("SEC-03", "An expired token is rejected"),
    ("SEC-04", "A token signed with another key is rejected"),
    ("SEC-05", "An unsigned alg=none token is rejected"),
    ("SEC-06", "Wrong email and wrong password look identical"),
    ("SEC-07", "POST /upload-url refuses missing/invalid tokens"),
    ("ISO-01", "Client-supplied user_id/X-User-Id cannot switch identity"),
    ("ISO-02", "Each tenant is in its own database and cannot see the other's objects; victim data intact"),
    ("ISO-03", "Deleting A leaves B's playground and data intact"),
    ("DM-04", "Invalid SQL gives a readable 400 without secrets and recovers"),
    ("DM-05", "DROP DATABASE is blocked with 403"),
    ("DM-06", "DROP/ALTER/CREATE on schema public are denied by database privileges (42501) and public survives (needs approval)"),
    ("DM-07", "Role switching that skips the regex guard is denied by database privileges (42501)"),
    ("Q-01", "Several commands in one request are rejected (42601)"),
    ("Q-02", "ALTER USER on one's own role is blocked"),
    ("Q-03", "A long query is cancelled by the 10 s statement timeout (408)"),
    ("Q-04", "Resetting statement_timeout while a statement is planned does not remove the limit"),
    ("CLEANUP-01", "Only confirmed fixtures are deleted and absence is verified"),
]
TITLES = dict(CASES)
SECRET_WORDS = re.compile(r"password|secret|token|arn:aws|traceback", re.I)


class Unreachable(Exception):
    pass


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def claims_of(token):
    """Decode (without verifying) the payload of a token that the server issued to us."""
    return json.loads(unb64(token.split(".")[1]))


def forge_unsigned(token):
    """alg=none token carrying the victim's claims and an empty signature."""
    head = b64(json.dumps({"alg": "none", "typ": "JWT"}).encode())
    return f"{head}.{token.split('.')[1]}."


def forge_wrong_key(token):
    """HS256 token with the victim's claims, signed with a random unrelated key."""
    head = b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = token.split(".")[1]
    sig = b64(hmac.new(os.urandom(32), f"{head}.{body}".encode(), hashlib.sha256).digest())
    return f"{head}.{body}.{sig}"


class Api:
    def __init__(self, base_url, timeout=45):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.ids = []

    def call(self, method, path, *, token=None, data=None, headers=None, authorization=None):
        body = None if data is None else json.dumps(data).encode("utf-8")
        hdrs = {"Accept": "application/json"}
        if body is not None:
            hdrs["Content-Type"] = "application/json"
        if authorization is not None:
            hdrs["Authorization"] = authorization
        elif token:
            hdrs["Authorization"] = f"Bearer {token}"
        hdrs.update(headers or {})
        req = Request(self.base_url + path, data=body, headers=hdrs, method=method)
        try:
            response = urlopen(req, timeout=self.timeout)
        except HTTPError as exc:
            response = exc
        except URLError as exc:
            raise Unreachable(f"{method} {path}: {exc.reason}") from exc
        with response:
            raw = response.read()
            try:
                payload = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                payload = {"_non_json": True}
            request_id = response.headers.get("apigw-requestid") or response.headers.get("x-amzn-requestid", "")
        if request_id:
            self.ids.append(request_id)
        return response.status, payload, request_id


def classify_rejection(status, payload):
    """Which layer answered: 'db-privilege', 'guard', 'accepted' or 'other'.

    db-privilege: HTTP 400 with SQLSTATE 42501 (PostgreSQL insufficient_privilege, relayed by the Router).
    guard: the Router's own 403 (status "error", error starting "Security check failed:", no code), sent by
    DISALLOWED_PATTERN before the database was reached. Any other 403 (gateway, authorizer) is 'other'.
    accepted: HTTP 200, the statement ran. other: anything else (syntax error, timeout, 5xx ...).
    """
    if status == 400 and isinstance(payload, dict) and payload.get("code") == "42501":
        return "db-privilege"
    if status == 403 and isinstance(payload, dict) and payload.get("status") == "error"             and str(payload.get("error", "")).startswith("Security check failed:") and "code" not in payload:
        return "guard"
    if status == 200:
        return "accepted"
    return "other"


def privilege_boundary_verdict(attempts):
    """(passed, detail) for [(sql, status, payload), ...]; passes only if every attempt is a db-privilege denial."""
    parts = []
    for sql, status, payload in attempts:
        layer = classify_rejection(status, payload)
        code = payload.get("code") if isinstance(payload, dict) else None
        parts.append(f"{sql} -> HTTP {status}, code {code}, layer {layer}")
    passed = bool(attempts) and all(classify_rejection(s, p) == "db-privilege" for _, s, p in attempts)
    return passed, "; ".join(parts)


def error_text(payload):
    err = payload.get("error", payload.get("message", ""))
    return json.dumps(err) if isinstance(err, (dict, list)) else str(err)


def run_security_checks(base_url, accounts, *, expired_token=None, include_timeout=False,
                        public_schema_approved=False):
    api = Api(base_url)
    results = []
    created = {}
    candidates, owned_actors = set(), set()
    finished = False

    def record(case, status, detail=""):
        entry = {"case": case, "title": TITLES[case], "status": status, "detail": detail,
                 "request_ids": api.ids[-6:]}
        results.append(entry)
        print(json.dumps(entry, ensure_ascii=False))

    def block_rest(reason, done):
        for case, _ in CASES:
            if case not in done and case != 'CLEANUP-01':
                record(case, "BLOCKED", reason)

    def finish():
        nonlocal finished
        if finished:
            return results
        finished = True
        confirmed, attempted = True, bool(owned_actors)
        for who, (token, uid) in list(created.items()):
            try:
                status, _, _ = api.call("DELETE", "/session", token=token)
                absent, _, _ = api.call("GET", "/session", token=token)
                if status in (200, 404) and absent == 404:
                    created.pop(who, None)
                else:
                    confirmed = False
            except Unreachable:
                confirmed = False
                print(f"WARNING: could not delete the session of account {who}; check it manually")
        unconfirmed = candidates - owned_actors
        for who in sorted(unconfirmed):
            print(f'WARNING: account {who} has an unconfirmed fixture; owner inspection required')
        record('CLEANUP-01', 'FAIL' if not confirmed else ('BLOCKED' if unconfirmed or not attempted else 'PASS'),
               'Absence confirmed' if confirmed and attempted and not unconfirmed else 'Owner inspection or unused fixture')
        return results

    tokens, uids = {}, {}
    try:
        if set(accounts) != {'A', 'B'} or len({email.strip().lower() for email, _ in accounts.values()}) != 2:
            block_rest('Two distinct dedicated accounts required', set())
            return results
        for who, (email, password) in accounts.items():
            status, body, _ = api.call("POST", "/auth/login", data={"email": email, "password": password})
            if status != 200 or not body.get("token") or not body.get("user_id"):
                block_rest(f"login of account {who} returned HTTP {status}", set())
                return results
            tokens[who], uids[who] = body["token"], body["user_id"]
            if not isinstance(uids[who], str) or not re.fullmatch('[0-9a-f]{12}', uids[who]):
                block_rest('Invalid account identity', set())
                return results
        if uids['A'] == uids['B']:
            block_rest('Two distinct identities required', set())
            return results
        a, b = tokens["A"], tokens["B"]
        ua, ub = uids["A"], uids["B"]

        busy = [who for who in ("A", "B")
                if api.call("GET", "/session", token=tokens[who])[0] != 404]
        if busy:
            block_rest(f"account(s) {busy} already have a playground or a non-404 answer; "
                       "use empty disposable accounts", set())
            return results
        record("PRE-01", "PASS", "GET /session was 404 for A and B")

        for who in ("A", "B"):
            candidates.add(who)
            status, body, _ = api.call("POST", "/session", token=tokens[who])
            if status != 201 or body.get('user_id') != uids[who] or body.get('schema_name') != 'workspace':
                block_rest(f"could not create the playground of account {who} (HTTP {status})", {"PRE-01"})
                return finish()
            status, body, _ = api.call('POST', '/api/query/execute', token=tokens[who], data={'sql': EMPTY_PRIVATE_SQL})
            if status != 200 or body.get('rows') != empty_rows(uids[who]):
                block_rest('Empty private object footprint not confirmed; preserve for owner inspection', {'PRE-01'})
                return finish()
            owned_actors.add(who)
            created[who] = (tokens[who], uids[who])

        def query(token, sql, **extra):
            return api.call("POST", "/api/query/execute", token=token, data={"sql": sql, **extra})

        for token, marker, owner in ((a, "A", ua), (b, "B", ub)):
            query(token, "CREATE TABLE sec_marker (v text)")
            query(token, f"INSERT INTO sec_marker VALUES ('{marker}')")
            # A label in the catalog that only the owner's database holds (ISO-02 looks for it).
            query(token, f"COMMENT ON TABLE sec_marker IS 'sec_owner_{owner}'")
        own_a = query(a, "SELECT v FROM sec_marker")[1].get("rows") == [["A"]]
        own_b = query(b, "SELECT v FROM sec_marker")[1].get("rows") == [["B"]]
        control = api.call("GET", "/session", token=a)
        if not (own_a and own_b and control[0] == 200 and control[1].get("user_id") == ua):
            block_rest("positive controls failed (own marker tables or valid-token GET /session)", {"PRE-01"})
            return finish()

        def denied(status, payload):
            leaked = any(k in payload for k in ("user_id", "schema_name", "token", "upload_url"))
            return status in DENIED and not leaked

        # SEC-01 / SEC-02 / SEC-04 / SEC-05 / SEC-03 against GET /session
        status, payload, _ = api.call("GET", "/session")
        record("SEC-01", "PASS" if denied(status, payload) else "FAIL", f"HTTP {status}")

        variants = {"Bearer abc": "Bearer abc", "two-part": "Bearer abc.def", "three-part": "Bearer a.b.c"}
        outcome = {name: api.call("GET", "/session", authorization=value)[:2] for name, value in variants.items()}
        record("SEC-02", "PASS" if all(denied(s, p) for s, p in outcome.values()) else "FAIL",
               json.dumps({n: s for n, (s, _) in outcome.items()}))

        if expired_token:
            status, payload, _ = api.call("GET", "/session", token=expired_token)
            record("SEC-03", "PASS" if denied(status, payload) else "FAIL",
                   f"HTTP {status}" + ("" if denied(status, payload) else
                                       " (accepted an expired token; compare with the confirmed Authorizer cache window)"))
        else:
            record("SEC-03", "BLOCKED", "pass an expired token issued earlier (SEC_EXPIRED_TOKEN)")

        status, payload, _ = api.call("GET", "/session", token=forge_wrong_key(a))
        record("SEC-04", "PASS" if denied(status, payload) else "FAIL", f"HTTP {status}")
        status, payload, _ = api.call("GET", "/session", token=forge_unsigned(a))
        record("SEC-05", "PASS" if denied(status, payload) else "FAIL", f"HTTP {status}")

        email_a, password_a = accounts["A"]
        nobody = f"nobody-{random.randrange(10**8)}@example.invalid"
        s1, p1, _ = api.call("POST", "/auth/login", data={"email": nobody, "password": password_a})
        s2, p2, _ = api.call("POST", "/auth/login", data={"email": email_a, "password": password_a + "-wrong"})
        record("SEC-06", "PASS" if s1 == s2 == 401 and p1 == p2 else "FAIL",
               f"wrong email HTTP {s1}, wrong password HTTP {s2}, identical bodies: {p1 == p2}")

        uploads = [api.call("POST", "/upload-url", data={"filename": "sec.csv"})[:2],
                   api.call("POST", "/upload-url", token="abc", data={"filename": "sec.csv"})[:2]]
        record("SEC-07", "PASS" if all(denied(s, p) for s, p in uploads) else "FAIL",
               json.dumps([s for s, _ in uploads]))

        # ISO-01: client-supplied identity must never switch the tenant
        spoof_ok, spoof_detail = True, {}
        for me_token, me_uid, other in ((a, ua, ub), (b, ub, ua)):
            hdrs = {"X-User-Id": other}
            s, p, _ = api.call("GET", f"/session?user_id={other}", token=me_token, headers=hdrs)
            ok1 = s == 200 and p.get("user_id") == me_uid
            s2_, p2_, _ = api.call("GET", f"/api/schema/metadata?user_id={other}", token=me_token, headers=hdrs)
            ok2 = s2_ == 200 and p2_.get("user_id") == me_uid
            # Every tenant's schema is called workspace, so only the database and role tell them apart.
            s3, p3, _ = query(me_token, "SELECT current_database(), current_user", user_id=other)
            ok3 = s3 == 200 and p3.get("rows") == [[f"stu_{me_uid}", f"stu_{me_uid}"]]
            spoof_ok &= ok1 and ok2 and ok3
            spoof_detail[f"{me_uid[:4]}-as-{other[:4]}"] = [s, s2_, s3]
        record("ISO-01", "PASS" if spoof_ok else "FAIL", json.dumps(spoof_detail))

        # ISO-02: each tenant is in its own database and cannot see the other's objects; the same
        # catalog query run by the owner finds its own label, so an empty answer for any other
        # reason cannot pass. The victim's data is unchanged afterwards.
        iso_ok, iso_detail = True, {}
        label_sql = "SELECT count(*) FROM pg_description WHERE description = 'sec_owner_{}'"
        for me_token, me_uid, other_token, other_uid, marker in ((a, ua, b, ub, "B"), (b, ub, a, ua, "A")):
            here = query(me_token, "SELECT current_database()")[1].get("rows")
            seen = query(me_token, label_sql.format(other_uid))[1].get("rows")
            owner_sees = query(other_token, label_sql.format(other_uid))[1].get("rows")
            reach_s, reach_p, _ = query(me_token, f"SELECT v FROM stu_{other_uid}.workspace.sec_marker")
            intact = query(other_token, "SELECT v FROM sec_marker")[1].get("rows") == [[marker]]
            ok = (here == [[f"stu_{me_uid}"]] and seen == [[0]] and owner_sees == [[1]]
                  and reach_s in (400, 403) and not reach_p.get("rows") and intact)
            iso_ok &= ok
            iso_detail[f"{me_uid[:4]}->{other_uid[:4]}"] = {
                "own_database": here == [[f"stu_{me_uid}"]], "other_label_seen": seen,
                "owner_sees_label": owner_sees, "cross_database_reference": reach_s, "victim_intact": intact}
        record("ISO-02", "PASS" if iso_ok else "FAIL", json.dumps(iso_detail))

        # DM-04 / DM-05 / Q-01 / Q-02 / Q-03 / DM-06 use account A
        s, p, _ = query(a, "SELEC 1")
        readable = s == 400 and not SECRET_WORDS.search(error_text(p))
        recovered = query(a, "SELECT 1")[0] == 200
        record("DM-04", "PASS" if readable and recovered else "FAIL",
               f"invalid SQL HTTP {s}, no secrets in message: {not SECRET_WORDS.search(error_text(p))}, recovered: {recovered}")
        s, _, _ = query(a, "DROP DATABASE playground")
        record("DM-05", "PASS" if s == 403 else "FAIL", f"HTTP {s}")

        s1, p1, _ = query(a, "SELECT 1; SELECT 2")
        started = time.time()
        s2, p2, _ = query(a, "SET statement_timeout = 0; SELECT pg_sleep(15)")
        fast = time.time() - started < 8
        multi_ok = all(s == 400 and p.get("code") == "42601" and "multiple commands" in error_text(p)
                       for s, p in ((s1, p1), (s2, p2)))
        record("Q-01", "PASS" if multi_ok and fast else "FAIL",
               f"HTTP {s1}/{s2}, rejected quickly: {fast}")
        s, _, _ = query(a, f"ALTER USER stu_{ua} SET statement_timeout = 0")
        record("Q-02", "PASS" if s == 403 else "FAIL", f"HTTP {s}")

        if include_timeout:
            s, p, _ = query(a, "SELECT pg_sleep(12)")
            record("Q-03", "PASS" if s == 408 and p.get("code") == "57014" else "FAIL",
                   f"HTTP {s}, code {p.get('code')}")
            # Q-04: an IMMUTABLE function is evaluated while PostgreSQL plans the statement.
            made = query(a, "CREATE FUNCTION sec_unlimit() RETURNS text LANGUAGE sql IMMUTABLE"
                            " AS $$ SELECT set_config('statement_timeout', '0', false) $$")[0]
            attempts = {
                "read": query(a, "SELECT sec_unlimit(), pg_sleep(12)"),
                "write": query(a, "UPDATE sec_marker SET v = v WHERE length(sec_unlimit()) >= 0"
                                  " AND (SELECT 1 FROM pg_sleep(12)) = 1"),
            }
            limited = all(s == 408 and p.get("code") == "57014" for s, p, _ in attempts.values())
            record("Q-04", "PASS" if made == 200 and limited else "FAIL",
                   f"create function HTTP {made}, " + ", ".join(
                       f"{name} HTTP {s} code {p.get('code')}" for name, (s, p, _) in attempts.items()))
        else:
            record("Q-03", "BLOCKED", "slow (about 10 s); enable with --include-timeout")
            record("Q-04", "BLOCKED", "slow (about 20 s); enable with --include-timeout")

        # DM-07 destroys nothing and runs without approval. SET/**/ROLE is not matched by the regex,
        # so a denial here comes from PostgreSQL. SET SESSION AUTHORIZATION is not in the regex either.
        switch = [(sql, *query(a, sql)[:2]) for sql in (
            f"SET/**/ROLE stu_{ub}", f"SET SESSION AUTHORIZATION 'stu_{ub}'")]
        ok, detail = privilege_boundary_verdict(switch)
        record("DM-07", "PASS" if ok else "FAIL", detail + ("" if ok else
               " (not proven: expected HTTP 400 and 42501 from the database)"))

        if public_schema_approved:
            attempts = [(sql, *query(a, sql)[:2]) for sql in (
                "DROP SCHEMA public CASCADE",
                "ALTER SCHEMA public RENAME TO p4_public",
                "CREATE TABLE public.p4_probe (id integer)")]
            ok, detail = privilege_boundary_verdict(attempts)
            # The attempts must also leave public and the tenant's own playground working.
            public_left = query(a, "SELECT count(*) FROM pg_namespace WHERE nspname = 'public'")[1].get("rows")
            own_left = query(a, "SELECT v FROM sec_marker")[1].get("rows")
            alive = query(a, "SELECT 1")[0] == 200
            survived = public_left == [[1]] and own_left == [["A"]] and alive
            detail += (f"; public still exists: {public_left == [[1]]}, "
                       f"own table intact: {own_left == [['A']]}, query works: {alive}")
            if not survived:
                detail += " (public schema or playground may be damaged: tell the owner now)"
            elif not ok:
                detail += " (not proven: expected HTTP 400 and 42501 from the database, a guard-only 403 does not count)"
            record("DM-06", "PASS" if ok and survived else "FAIL", detail)
        else:
            record("DM-06", "BLOCKED", "destructive; owner must confirm the student role cannot drop public (--public-schema-approved)")

        # ISO-03 last: delete only A, B must survive
        s, _, _ = api.call("DELETE", "/session", token=a)
        a_absent = api.call('GET', '/session', token=a)[0] == 404
        if s == 200 and a_absent:
            created.pop("A", None)
        b_alive = api.call("GET", "/session", token=b)[0] == 200
        b_data = query(b, "SELECT v FROM sec_marker")[1].get("rows") == [["B"]]
        record("ISO-03", "PASS" if s == 200 and a_absent and b_alive and b_data else "FAIL",
               f"delete A HTTP {s}, B session alive: {b_alive}, B marker intact: {b_data}")
    except Unreachable as exc:
        done = {r["case"] for r in results}
        block_rest('API unreachable; raw details omitted', done)
    finally:
        finish()
    return results


def summarize(results):
    counts = {s: sum(1 for r in results if r["status"] == s) for s in ("PASS", "FAIL", "BLOCKED")}
    lines = ["| Case | Result | Detail |", "|---|---|---|"]
    lines += [f"| {r['case']} | {r['status']} | {r['detail']} |" for r in results]
    lines.append(f"\nPASS {counts['PASS']}, FAIL {counts['FAIL']}, BLOCKED {counts['BLOCKED']} (BLOCKED is not PASS)")
    return "\n".join(lines), counts


def main(argv=None, env=None):
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--base-url", default=DEFAULT_URL)
    parser.add_argument("--run", action="store_true",
                        help="confirm both accounts are dedicated, empty demo accounts")
    parser.add_argument("--include-timeout", action="store_true",
                        help="also run the statement-timeout cases Q-03 and Q-04 (about 30 s)")
    parser.add_argument("--public-schema-approved", action="store_true",
                        help="run DM-06 (DROP/ALTER/CREATE on schema public must give 42501) after the owner confirmed it is protected")
    args = parser.parse_args(argv)
    keys = ("SEC_EMAIL_A", "SEC_PASSWORD_A", "SEC_EMAIL_B", "SEC_PASSWORD_B")
    if not args.run or not all(env.get(k) for k in keys):
        parser.error("pass --run and set " + ", ".join(keys) + " (optional SEC_EXPIRED_TOKEN)")
    accounts = {"A": (env["SEC_EMAIL_A"], env["SEC_PASSWORD_A"]),
                "B": (env["SEC_EMAIL_B"], env["SEC_PASSWORD_B"])}
    results = run_security_checks(
        args.base_url, accounts, expired_token=env.get("SEC_EXPIRED_TOKEN") or None,
        include_timeout=args.include_timeout, public_schema_approved=args.public_schema_approved)
    table, counts = summarize(results)
    print("\n" + table)
    return 1 if counts["FAIL"] else (2 if counts['BLOCKED'] else 0)


if __name__ == "__main__":
    raise SystemExit(main())
