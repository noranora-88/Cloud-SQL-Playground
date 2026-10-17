"""Capture real AWS evidence; run in the team's CloudShell after deployment.

python infra/capture_ops.py --expected-account 540712150684 --retention
No secret values or credentials are exported. Failed AWS calls fail the capture.
"""

import argparse
from datetime import datetime, timezone
import html
import json
from pathlib import Path

import boto3


def widgets(router, cleanup, database, region):
    common = {"width": 1200, "height": 500, "start": "-PT3H", "end": "PT0H",
              "region": region, "period": 300}
    return {
        "01-lambda": {**common, "title": "Router / Cleanup invocations, errors, duration (ms)",
            "stat": "Sum", "metrics": [
                ["AWS/Lambda", "Invocations", "FunctionName", router],
                ["AWS/Lambda", "Errors", "FunctionName", router],
                ["AWS/Lambda", "Invocations", "FunctionName", cleanup],
                ["AWS/Lambda", "Errors", "FunctionName", cleanup],
                ["AWS/Lambda", "Duration", "FunctionName", router, {"stat": "Average", "yAxis": "right"}]]},
        "02-rds": {**common, "title": "RDS PostgreSQL: CPU (%), connections (right axis)",
            "stat": "Average", "metrics": [
                ["AWS/RDS", "CPUUtilization", "DBInstanceIdentifier", database],
                ["AWS/RDS", "DatabaseConnections", "DBInstanceIdentifier", database, {"yAxis": "right"}]]},
    }


def log_svg(events, account, captured):
    lines = ["CloudWatch cleanup evidence", f"Account {account} | Captured {captured}"]
    for event in events[-12:]:
        stamp = datetime.fromtimestamp(event["timestamp"] / 1000, timezone.utc).isoformat()
        lines.append(stamp)
        message = event["message"].strip()
        lines.extend(message[i:i + 130] for i in range(0, len(message), 130))
    if not events:
        lines.append("No matching logs. Cleanup completion is NOT verified.")
    text = "".join(f'<text x="24" y="{40 + n * 22}">{html.escape(line)}</text>' for n, line in enumerate(lines))
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="1400" height="{80 + len(lines) * 22}"><rect width="100%" height="100%" fill="white"/><g fill="#172032" font-family="monospace" font-size="15">{text}</g></svg>'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-account", required=True)
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--router", default="test-infra-lambda")
    parser.add_argument("--cleanup", default="sqlpg-cleanup")
    parser.add_argument("--database", default="sqlpg-postgres")
    parser.add_argument("--output", default="evidence/person5")
    parser.add_argument("--retention", action="store_true", help="Set existing project Lambda log groups to 7 days")
    args = parser.parse_args()
    session = boto3.Session(region_name=args.region)
    identity = session.client("sts").get_caller_identity()
    if identity["Account"] != args.expected_account:
        raise SystemExit("Wrong AWS account; capture aborted")
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    logs, cw = session.client("logs"), session.client("cloudwatch")
    captured = datetime.now(timezone.utc).isoformat()
    functions = []
    for page in session.client("lambda").get_paginator("list_functions").paginate():
        functions.extend(f for f in page["Functions"] if f["FunctionName"].startswith("sqlpg-") or f["FunctionName"] == args.router)
    metadata = {"account": identity["Account"], "captured_at": captured, "functions": [
        {key: f.get(key) for key in ("FunctionName", "Handler", "CodeSha256", "LastModified", "MemorySize", "Timeout")}
        for f in functions], "log_groups": []}
    for f in functions:
        group = "/aws/lambda/" + f["FunctionName"]
        groups = logs.describe_log_groups(logGroupNamePrefix=group)["logGroups"]
        for item in groups:
            if item["logGroupName"] == group:
                if args.retention:
                    logs.put_retention_policy(logGroupName=group, retentionInDays=7)
                    item["retentionInDays"] = 7
                metadata["log_groups"].append({k: item.get(k) for k in ("logGroupName", "retentionInDays", "storedBytes")})
    db = session.client("rds").describe_db_instances(DBInstanceIdentifier=args.database)["DBInstances"][0]
    metadata["database"] = {k: db.get(k) for k in ("DBInstanceIdentifier", "Engine", "EngineVersion", "DBInstanceClass", "MultiAZ", "StorageType", "AllocatedStorage", "DBInstanceStatus")}
    for name, widget in widgets(args.router, args.cleanup, args.database, args.region).items():
        response = cw.get_metric_widget_image(MetricWidget=json.dumps(widget), OutputFormat="png")
        (output / (name + ".png")).write_bytes(response["MetricWidgetImage"])
    events = []
    for page in logs.get_paginator("filter_log_events").paginate(
            logGroupName="/aws/lambda/" + args.cleanup,
            startTime=int(datetime.now(timezone.utc).timestamp() * 1000) - 3 * 3600 * 1000,
            filterPattern='"cleanup"'):
        events.extend({k: e[k] for k in ("timestamp", "message", "eventId")} for e in page.get("events", []))
    events.sort(key=lambda e: e["timestamp"])
    metadata["cleanup_events"] = events
    (output / "03-cleanup.svg").write_text(log_svg(events, identity["Account"], captured), encoding="utf-8")
    (output / "evidence.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"Saved evidence to {output}. Inspect for actual deletion and non-empty metrics before using in slides.")


if __name__ == "__main__":
    main()
