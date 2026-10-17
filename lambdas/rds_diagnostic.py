import json
import logging
import os

from lambdas.shared import db

logger = logging.getLogger(__name__)


def lambda_handler(event, context):
    missing = [name for name in ("DB_HOST", "DB_SECRET_NAME") if not os.environ.get(name)]
    if missing:
        return {
            "statusCode": 500,
            "body": json.dumps({
                "status": "error",
                "stage": "config",
                "missing": missing,
            }),
        }

    stage = "connect"
    conn = None

    try:
        conn = db.master()
        stage = "query"
        row = conn.run("SELECT current_database(), current_user, 1")[0]
        stage = "tls"
        tls = conn.run("SELECT ssl, version, cipher FROM pg_stat_ssl WHERE pid = pg_backend_pid()")
        encrypted, tls_version, cipher = tls[0] if tls else (False, None, None)

        return {
            "statusCode": 200,
            "body": json.dumps({
                "status": "ok",
                "database": row[0],
                "db_user": row[1],
                "probe": row[2],
                "tls": {
                    "encrypted": bool(encrypted),
                    "version": tls_version,
                    "cipher": cipher,
                    # True only when DB_SSL_CA_FILE is set; then the connection above would have
                    # failed unless the certificate and host name of the server were valid.
                    "server_certificate_verified": db.tls_context() is not None,
                },
            }),
        }
    except Exception as exc:
        logger.exception("RDS diagnostic failed at %s", stage)
        return {
            "statusCode": 500,
            "body": json.dumps({
                "status": "error",
                "stage": stage,
                "error_type": type(exc).__name__,
            }),
        }
    finally:
        if conn is not None:
            conn.close()