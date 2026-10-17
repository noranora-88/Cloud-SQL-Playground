"""Exercise the deployed HTTP API with a dedicated, empty demo account.

No AWS SDK or local credentials are needed. This script changes and then deletes
the caller's playground. Shared snapshots created by the API remain in DynamoDB.
"""

import argparse
import json
import os
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
if __package__:
    from tests.fixture_guard import SQL as EMPTY_PRIVATE_SQL, empty_rows
else:  # Preserve direct invocation: python tests/run_live_e2e.py --run.
    from fixture_guard import SQL as EMPTY_PRIVATE_SQL, empty_rows


DEFAULT_URL = "https://68wnttcz0k.execute-api.us-east-1.amazonaws.com"


class CheckFailed(Exception):
    """A live response did not match the expected API contract."""


# What POST /datasets/import returned for school before GET /datasets sent row_counts.
LEGACY_SCHOOL_COUNTS = {"students": 50, "enrollments": 150}


def expected_counts(listing, dataset_id):
    """Row counts the API itself promises for a dataset, from the body of GET /datasets."""
    for item in listing.get("datasets", []):
        if item.get("dataset_id") == dataset_id and item.get("row_counts"):
            return item["row_counts"]
    return LEGACY_SCHOOL_COUNTS


def listing_promises_counts(listing, dataset_id):
    """True when GET /datasets lists the dataset with non-empty row_counts."""
    return any(item.get("dataset_id") == dataset_id and bool(item.get("row_counts"))
               for item in listing.get("datasets", []))


def request(base_url, method, path, *, token=None, data=None, headers=None):
    body = None if data is None else json.dumps(data).encode("utf-8")
    request_headers = {"Accept": "application/json"}
    if body is not None:
        request_headers["Content-Type"] = "application/json"
    if token:
        request_headers["Authorization"] = f"Bearer {token}"
    request_headers.update(headers or {})
    req = Request(base_url + path, data=body, headers=request_headers, method=method)
    try:
        response = urlopen(req, timeout=45)
    except HTTPError as exc:
        response = exc
    except URLError as exc:
        raise CheckFailed(f"{method} {path}: connection failed: {exc.reason}") from exc
    with response:
        raw = response.read()
        try:
            payload = json.loads(raw) if raw else {}
        except json.JSONDecodeError as exc:
            raise CheckFailed(f"{method} {path}: response is not JSON") from exc
        req_id = response.headers.get("apigw-requestid") or response.headers.get("x-amzn-requestid", "")
        return response.status, payload, req_id


def check(name, base_url, method, path, expected, *, token=None, data=None,
          headers=None, predicate=None, results=None):
    started = time.monotonic()
    status, payload, request_id = request(
        base_url, method, path, token=token, data=data, headers=headers
    )
    seconds = round(time.monotonic() - started, 2)
    passed = status in expected and (predicate(payload) if predicate else True)
    result = {"step": name, "method": method, "path": path,
              "status": status, "request_id": request_id, "pass": passed,
              "seconds": seconds}
    results.append(result)
    print(json.dumps(result, ensure_ascii=False))
    if not passed:
        raise CheckFailed(f"{name}: expected HTTP {sorted(expected)} and matching body; got {status}")
    return payload


def run(base_url, email, password):
    results = []
    token = None
    uid = None
    created = False
    candidate = False
    deleted = False
    try:
        check("health", base_url, "GET", "/health", {200}, results=results,
              predicate=lambda body: body.get("status") == "ok")
        check("wrong password", base_url, "POST", "/auth/login", {401},
              data={"email": email, "password": password + "-wrong"}, results=results)
        login = check("login", base_url, "POST", "/auth/login", {200},
                      data={"email": email, "password": password}, results=results,
                      predicate=lambda body: bool(body.get("token") and body.get("user_id")))
        token, uid = login["token"], login["user_id"]
        check("no token", base_url, "GET", "/session", {401, 403}, results=results)
        check("upload without token", base_url, "POST", "/upload-url", {401},
              data={"filename": "e2e-check.csv"}, results=results)

        # Never delete or reset a playground that existed before this run.
        # A 409 may mean an existing session is busy or being deleted.
        check("empty starting session", base_url, "GET", "/session", {404},
              token=token, results=results)
        candidate = True
        session = check("create session", base_url, "POST", "/session", {201},
                        token=token, results=results,
                        predicate=lambda body: body.get("user_id") == uid
                        and body.get("schema_name") == f"user_{uid}")
        check("empty private object footprint", base_url, "POST", "/api/query/execute", {200},
              token=token, data={"sql": EMPTY_PRIVATE_SQL}, results=results,
              predicate=lambda body: body.get("rows") == empty_rows(uid))
        created = True
        check("session status", base_url, "GET", "/session", {200},
              token=token, results=results,
              predicate=lambda body: body.get("status") == "ACTIVE"
              and body.get("created_at") == session.get("created_at"))
        listing = check("datasets", base_url, "GET", "/datasets", {200}, token=token,
                        results=results, predicate=lambda body: any(
                            item.get("dataset_id") == "school" for item in body.get("datasets", [])))
        counts = expected_counts(listing, "school")
        check("import school", base_url, "POST", "/datasets/import", {200},
              token=token, data={"dataset_id": "school"}, results=results,
              predicate=lambda body: body.get("rows_imported") == counts)
        check("schema metadata", base_url, "GET", "/api/schema/metadata", {200},
              token=token, results=results,
              predicate=lambda body: {"students", "enrollments"}.issubset(
                  {table.get("name") for table in body.get("tables", [])}))
        sql = "SELECT * FROM students LIMIT 5"
        check("query", base_url, "POST", "/api/query/execute", {200},
              token=token, data={"sql": sql}, results=results,
              predicate=lambda body: body.get("status") == "success"
              and len(body.get("rows", [])) == 5)
        check("explain", base_url, "POST", "/api/query/execute", {200},
              token=token, data={"sql": sql, "explain": True}, results=results,
              predicate=lambda body: body.get("explain") is not None)
        check("blocked SQL", base_url, "POST", "/api/query/execute", {403},
              token=token, data={"sql": "DROP DATABASE playground"}, results=results)
        check("history", base_url, "GET", "/api/query/history", {200},
              token=token, results=results,
              predicate=lambda body: any(item.get("sql") == sql
                                         for item in body.get("history", [])))
        share = check("create share", base_url, "POST", "/api/playground/share", {201},
                      token=token, data={"sql": sql, "dataset_id": "school",
                                         "title": "E2E check"}, results=results,
                      predicate=lambda body: bool(body.get("share_id")))
        check("public share", base_url, "GET", "/api/playground/share?" +
              urlencode({"id": share["share_id"]}), {200}, results=results,
              predicate=lambda body: body.get("sql") == sql)
        check("upload URL", base_url, "POST", "/upload-url", {200}, token=token,
              data={"filename": "e2e-check.csv", "content_type": "text/csv"},
              results=results, predicate=lambda body: body.get("s3_key") ==
              f"uploads/{uid}/e2e-check.csv" and bool(body.get("upload_url")))
        check("spoofed header ignored", base_url, "GET", "/session", {200},
              token=token, headers={"X-User-Id": "deadbeef9999"}, results=results,
              predicate=lambda body: body.get("user_id") == uid)
        # Older APIs may omit these datasets; preserve compatibility with their listing.
        for dataset_id in ('company', 'shop'):
            if listing_promises_counts(listing, dataset_id):
                dataset_counts = expected_counts(listing, dataset_id)
                check(f"import {dataset_id}", base_url, "POST", "/datasets/import", {200},
                      token=token, data={"dataset_id": dataset_id}, results=results,
                      predicate=lambda body: body.get("rows_imported") == dataset_counts)
                check(f"reset {dataset_id}", base_url, "POST", "/api/dataset/reset", {200},
                      token=token, data={"dataset_id": dataset_id}, results=results,
                      predicate=lambda body: body.get("rows_imported") == dataset_counts)
        check("reset school", base_url, "POST", "/api/dataset/reset", {200},
              token=token, data={"dataset_id": "school"}, results=results,
              predicate=lambda body: body.get("rows_imported") == counts)
        check("delete session", base_url, "DELETE", "/session", {200},
              token=token, results=results,
              predicate=lambda body: body.get("status") == "DELETED" and set(
                  body.get("actions", [])) ==
                  {"schema_dropped", "secret_deleted", "dynamo_deleted"})
        deleted = True
        check("session gone", base_url, "GET", "/session", {404},
              token=token, results=results)
    except CheckFailed as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        if created and not deleted:
            print("Playground may still exist; inspect it before manual cleanup.", file=sys.stderr)
        elif candidate and not created:
            print("Unconfirmed fixture preserved; owner must inspect session.", file=sys.stderr)
        return 1
    print(f"PASS: {len(results)} live checks; request IDs are listed above.")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=DEFAULT_URL)
    parser.add_argument("--run", action="store_true",
                        help="confirm this is a dedicated empty test account and run live mutations")
    args = parser.parse_args()
    email = os.environ.get("E2E_EMAIL")
    password = os.environ.get("E2E_PASSWORD")
    if not args.run or not email or not password:
        parser.error("set E2E_EMAIL and E2E_PASSWORD, then pass --run when the Lab is open")
    return run(args.base_url.rstrip("/"), email, password)


if __name__ == "__main__":
    raise SystemExit(main())
