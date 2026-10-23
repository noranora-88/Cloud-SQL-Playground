import getpass

import pg8000.native

password = getpass.getpass("Database password: ")

# A playground role logs in to its own database (role and database share the name stu_<uid>).
conn = pg8000.native.Connection(
    user="stu_a11111111111",
    password=password,
    host="127.0.0.1",
    port=5432,
    database="stu_a11111111111",
)

try:
    result = conn.run(
        "SELECT current_database(), current_user, current_schema()"
    )
    print(result)
finally:
    conn.close()
