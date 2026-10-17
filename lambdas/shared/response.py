"""Uniform JSON responses for authentication Lambdas."""

import json


def json_object(event):
    """Read an optional JSON object body; reject malformed JSON and scalar/array bodies."""
    raw = event.get("body")
    if raw is None or raw == "":
        return {}
    try:
        body = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid JSON body") from exc
    if not isinstance(body, dict):
        raise ValueError("Request body must be a JSON object")
    return body


def _response(status, body):
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(body),
    }


def internal_error(context=None):
    """Text for the body of a 500 response.

    The exception text stays in the log: it can hold SQL, host names, secret names or ARNs.
    The Lambda request ID is the key to find that log entry.
    """
    request_id = getattr(context, "aws_request_id", None)
    return f"Internal error (request ID {request_id})" if request_id else "Internal error"


def ok(data, status=200):
    """Return a success response with a JSON payload."""
    return _response(status, data)


def err(status, code, message):
    """Return the team's standard JSON error response."""
    return _response(status, {"error": {"code": code, "message": message}})
