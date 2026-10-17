import getpass

import pg8000.native

password = getpass.getpass("Database password: ")

conn = pg8000.native.Connection(
    user="r_a11111111111",
    password=password,
    host="127.0.0.1",
    port=5432,
    database="playground",
)

try:
    result = conn.run(
        "SELECT current_database(), current_user, current_schema()"
    )
    print(result)
finally:
    conn.close()