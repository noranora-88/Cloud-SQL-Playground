from lambdas.shared.db import user_conn

conn = user_conn("c33333333333")
try:
    print(conn.run("SELECT current_user, current_schema()"))
    print(conn.run("SELECT to_regclass('provision_check')"))
finally:
    conn.close()