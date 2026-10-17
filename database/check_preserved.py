from lambdas.shared.db import user_conn

for uid in ("a11111111111", "b22222222222"):
    conn = user_conn(uid)
    try:
        print(uid, conn.run("SELECT * FROM students ORDER BY id"))
    finally:
        conn.close()