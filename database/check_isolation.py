from pg8000.exceptions import DatabaseError

from lambdas.shared.db import user_conn

pairs = [
    ("a11111111111", "b22222222222"),
    ("b22222222222", "a11111111111"),
]

for uid, other_uid in pairs:
    conn = user_conn(uid)
    try:
        # Must be able to read its own table.
        conn.run("SELECT * FROM students")

        # Must not be able to read another user's table.
        try:
            conn.run(f"SELECT * FROM user_{other_uid}.students")
        except DatabaseError as exc:
            if exc.args[0].get("C") != "42501":
                raise
            print(f"PASS: {uid} denied access to {other_uid}")
        else:
            raise RuntimeError(f"Isolation failed for {uid}")
    finally:
        conn.close()