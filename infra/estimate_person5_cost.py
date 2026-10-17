"""Reproducible planning estimate, USD before credits/tax; not an AWS bill."""

import csv
from decimal import Decimal as D
from pathlib import Path

SOURCES = {
    "rds": "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonRDS/current/us-east-1/index.json",
    "lambda": "https://aws.amazon.com/lambda/pricing/",
    "api": "https://aws.amazon.com/api-gateway/pricing/",
    "secrets": "https://aws.amazon.com/secrets-manager/pricing/",
    "ec2": "https://aws.amazon.com/ec2/instance-types/t3/",
    "privatelink": "https://aws.amazon.com/privatelink/pricing/",
    "dynamodb": "https://aws.amazon.com/dynamodb/pricing/on-demand/",
    "cloudwatch": "https://aws.amazon.com/cloudwatch/pricing/",
}

# Assumptions behind the additional rows (not measured; replace with measured values when available).
ITEM_KB = 8            # DynamoDB session item with up to 30 history entries; one write costs ceil(KB) WRU
WRITES_PER_QUERY = 3   # lease acquire + lease release + history update
POLL_SECONDS = 15      # frontend GET /session poll interval while the Editor is open
POLL_WRITES = 2        # lease acquire + release on GET /session
LOG_KB_PER_INVOCATION = 2


CORE_NOTES = {
    "RDS storage 20 GB (gp3 rate)": "scripts/setup_new_account.py creates 20 GB gp2, not gp3; the gp2 rate was not "
                                    "rechecked and the live StorageType is unconfirmed.",
}


def estimate(students):
    hours = D(730)
    student_hours = D(students) * 2 * 52 / 12
    requests = student_hours * 60  # assumption: one HTTP request per minute
    cleanup_requests = hours * 60 / 5
    duration_rate = D("0.0000166667")
    rows = [
        ("RDS db.t3.micro Single-AZ", hours, "hour", D("0.018"), SOURCES["rds"]),
        ("RDS storage 20 GB (gp3 rate)", D(20), "GB-month", D("0.115"), SOURCES["rds"]),
        ("Router + authorizer requests", requests * 2, "request", D("0.0000002"), SOURCES["lambda"]),
        ("Router 128 MB 200 ms + authorizer 128 MB 10 ms", requests * D("0.125") * D("0.21"), "GB-second", duration_rate, SOURCES["lambda"]),
        ("Cleanup requests (every 5 minutes)", cleanup_requests, "request", D("0.0000002"), SOURCES["lambda"]),
        ("Cleanup 256 MB 2 seconds (assumed average)", cleanup_requests * D("0.25") * 2, "GB-second", duration_rate, SOURCES["lambda"]),
        ("HTTP API", requests, "request", D("0.000001"), SOURCES["api"]),
        ("Two persistent secrets: master + JWT", D(2), "secret-month", D("0.4"), SOURCES["secrets"]),
        # One 2-hour session/week, plus 30-minute idle and worst 5-minute scan wait.
        ("User secrets with cleanup", D(students) * (D(2) + D(35)/60) * D(52)/12 / hours,
         "secret-month", D("0.4"), SOURCES["secrets"]),
    ]
    return [{"students": students, "item": name, "quantity": quantity, "unit": unit,
             "unit_price_usd": rate, "monthly_usd": quantity * rate,
             "source": source, "rate_checked": "2026-10-01",
             "group": "core", "basis": "price list / vendor page", "note": CORE_NOTES.get(name, "")}
            for name, quantity, unit, rate, source in rows]


def row(students, item, quantity, unit, rate, source, group, basis, note):
    return {"students": students, "item": item, "quantity": quantity, "unit": unit,
            "unit_price_usd": rate, "monthly_usd": quantity * rate, "source": source,
            "rate_checked": "2026-10-11", "group": group, "basis": basis, "note": note}


def requests_per_month(students):
    return D(students) * 2 * 52 / 12 * 60  # same 1 request/minute assumption as estimate()


def additional(students):
    """Costs the first estimate left out. Rates come from AWS pages' worked examples (not the rendered tables)."""
    reqs = requests_per_month(students)
    invocations = reqs * 2 + D(730) * 60 / 5
    group = "additional"
    return [
        row(students, "Secrets Manager interface VPC endpoint, 2 AZ (as in infra/vpc-core.yaml)", D(2) * 730,
            "endpoint-AZ-hour", D("0.01"), SOURCES["privatelink"], group, "page example",
            "Defined in infra/vpc-core.yaml on main since PR #29 (2 AZ). Person 1 reports it is live but cut to "
            "1 AZ for now (about $7.30); no describe-vpc-endpoints output seen."),
        row(students, "DynamoDB on-demand writes (3 per query x 8 KB item)", reqs * WRITES_PER_QUERY * ITEM_KB / 1_000_000,
            "million WRU", D("0.625"), SOURCES["dynamodb"], group, "page example + assumption",
            "Item size and mix of requests are assumptions; measure the item size."),
        row(students, "DynamoDB on-demand reads (2 RCU per query)", reqs * 2 / 1_000_000,
            "million RCU", D("0.125"), SOURCES["dynamodb"], group, "page example + assumption", ""),
        row(students, "Secrets Manager API calls (1 per query)", reqs / 10_000, "10k calls",
            D("0.05"), SOURCES["secrets"], group, "page example + assumption",
            "user_conn reads the per-user secret on every database request."),
        row(students, "CloudWatch standard alarm (1)", D(1), "alarm-month", D("0.10"),
            SOURCES["cloudwatch"], group, "page example", "Dashboard assumed within the 3 free dashboards."),
        row(students, "CloudWatch Logs ingestion", invocations * LOG_KB_PER_INVOCATION / 1_000_000,
            "GB", D("0.50"), SOURCES["cloudwatch"], group, "page example + assumption",
            "2 KB per invocation; storage cost at 7-day retention is negligible and not priced here."),
    ]


def polling(students):
    """Sensitivity: the delivered frontend polls GET /session every POLL_SECONDS while the Editor is open."""
    extra = D(students) * 2 * 52 / 12 * 3600 / POLL_SECONDS
    group = "sensitivity: frontend polling"
    return [
        row(students, "Polling: HTTP API requests", extra, "request", D("0.000001"), SOURCES["api"], group,
            "assumption", f"GET /session every {POLL_SECONDS} s while the Editor is open"),
        row(students, "Polling: Lambda requests (router + authorizer)", extra * 2, "request", D("0.0000002"),
            SOURCES["lambda"], group, "assumption", ""),
        row(students, "Polling: Lambda duration (128 MB, ~60 ms + 10 ms)", extra * D("0.125") * D("0.07"),
            "GB-second", D("0.0000166667"), SOURCES["lambda"], group, "assumption", ""),
        row(students, "Polling: DynamoDB lease writes (2 x 8 KB)", extra * POLL_WRITES * ITEM_KB / 1_000_000,
            "million WRU", D("0.625"), SOURCES["dynamodb"], group, "page example + assumption", ""),
    ]


def main():
    rows = []
    for students in (50, 100):
        rows += estimate(students) + additional(students) + polling(students)
    output = Path(__file__).resolve().parents[1] / "docs" / "person5-cost-estimate.csv"
    with output.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for students in (50, 100):
        subset = estimate(students)
        subtotal = sum(r["monthly_usd"] for r in subset)
        compute_api = sum(r["monthly_usd"] for r in subset[2:7])
        extra = additional(students)
        extra_total = sum(r["monthly_usd"] for r in extra)
        endpoint = extra[0]["monthly_usd"]
        poll_total = sum(r["monthly_usd"] for r in polling(students))
        print(f"students={students} partial_subtotal=${subtotal:.4f}, lambda_and_http_api=${compute_api:.4f}")
        print(f"  additional=${extra_total:.4f} (of which VPC endpoint ${endpoint:.4f}); "
              f"core+additional=${subtotal + extra_total:.4f}; polling sensitivity +${poll_total:.4f}")
    print(f"EC2 t3.micro 730h compute only=${D('0.0104')*730:.4f}")
    print("Still excluded: S3, data transfer, backup beyond the free allowance, CPU credits, EC2 storage/IP, tax.")


if __name__ == "__main__":
    assert estimate(100)[0]["monthly_usd"] == D("13.140")
    assert estimate(100)[4]["quantity"] == D(8760)
    assert estimate(100)[6]["monthly_usd"] == 2 * estimate(50)[6]["monthly_usd"]
    main()
