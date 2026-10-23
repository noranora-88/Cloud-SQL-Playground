"""Manual local check: each of two playgrounds reads its own table and cannot log in to the other's.

Create the playgrounds first (db.create_playground for a11111111111 and b22222222222, each with a
students table). The full automated check is python -m lambdas.provisioning.isolation_probe --run.
"""

import os

from pg8000.exceptions import DatabaseError

from lambdas.shared.db import connect, tenant_name, user_conn

pairs = [
    ("a11111111111", "b22222222222"),
    ("b22222222222", "a11111111111"),
]

for uid, other_uid in pairs:
    conn = user_conn(uid)
    try:
        # Must be able to read its own table.
        conn.run("SELECT * FROM students")
    finally:
        conn.close()

    # Must not be able to log in to the other user's database.
    try:
        connect(user=tenant_name(uid), password=os.environ["LOCAL_USER_PASSWORD"],
                host=os.environ.get("LOCAL_USER_HOST", "127.0.0.1"),
                port=int(os.environ.get("LOCAL_USER_PORT", "5432")),
                database=tenant_name(other_uid)).close()
    except DatabaseError as exc:
        if exc.args[0].get("C") != "42501":
            raise
        print(f"PASS: {uid} denied access to {other_uid}")
    else:
        raise RuntimeError(f"Isolation failed for {uid}")
