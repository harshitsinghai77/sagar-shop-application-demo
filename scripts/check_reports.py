"""Throwaway check for the M7 owner reports API against the real tables.
python -m scripts.check_reports

Existing data is kept: numbers are compared before and after. Cleanup voids the sales and wastage,
soft-deletes the buy, and deactivates the item and vendor. Nothing is hard-deleted.
"""

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import scripts.local_server  # noqa: F401  sets the boto3 profile session and table names
from backend import db
from backend.app import lambda_handler

RUN = uuid.uuid4().hex[:6]
TODAY = db.ist_date(db.now_iso())


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def call(route: str, *, role: str = "owner", params=None, query=None, body=None) -> tuple[int, Any]:
    event = {
        "routeKey": route,
        "pathParameters": params,
        "queryStringParameters": query,
        "body": json.dumps(body) if body is not None else None,
        "requestContext": {"authorizer": {"jwt": {"claims": {"username": f"check-{role}", "cognito:groups": f"[{role}]"}}}},
    }
    result = lambda_handler(event, None)
    return result["statusCode"], json.loads(result["body"])


def ok(expected: int, route: str, **kwargs) -> dict[str, Any]:
    status, body = call(route, **kwargs)
    assert status == expected, (route, status, body)
    return body


def report(start: str = TODAY, end: str = TODAY) -> dict[str, Any]:
    return ok(200, "GET /api/reports", query={"from": start, "to": end})


def cleanup(made: dict[str, dict[str, Any]]) -> None:
    """Undo in dependency order: voids return stock, so the buy can then be soft-deleted. Failures are printed."""
    steps = [
        ("sale_full", "DELETE /api/sales/{id}"),
        ("sale_disc", "DELETE /api/sales/{id}"),
        ("waste", "DELETE /api/wastage/{id}"),
        ("buy", "DELETE /api/purchases/{id}"),
    ]
    for name, route in steps:
        if name in made:
            status, body = call(route, params={"id": made[name]["id"]}, query={"version": str(made[name]["version"])})
            print(f"cleanup {name}: {status}", "" if status == 200 else body)
    if "complaint" in made:
        status, body = call(
            "PUT /api/complaints/{id}",
            params={"id": made["complaint"]["id"]},
            body={"version": made["complaint"]["version"], "status": "resolved", "resolution_note": "check script cleanup"},
        )
        print("cleanup complaint:", status, "" if status == 200 else body)
    if "item" in made:
        item = made["item"]
        status, body = call(
            "PUT /api/items/{id}",
            params={"id": item["id"]},
            body={"name": item["name"], "category": item["category"], "shelf_life_days": item["shelf_life_days"],
                  "pack_sizes": item["pack_sizes"], "active": False, "version": item["version"]},
        )
        print("cleanup item:", status, "" if status == 200 else body)
    if "vendor" in made:
        vendor = made["vendor"]
        status, body = call("PUT /api/vendors/{id}", params={"id": vendor["id"]},
                            body={"name": vendor["name"], "active": False, "version": vendor["version"]})
        print("cleanup vendor:", status, "" if status == 200 else body)


def main() -> None:
    status, body = call("GET /api/reports", role="staff")
    assert status == 403 and body == {"error": "owner only"}, body
    before = report()

    made: dict[str, dict[str, Any]] = {}
    try:
        made["item"] = ok(201, "POST /api/items", body={
            "name": f"Check Reports {RUN}", "category": "Check", "shelf_life_days": 10,
            "pack_sizes": [{"size": "500g", "price_paise": 45000}],
        })
        made["vendor"] = ok(201, "POST /api/vendors", body={"name": f"Check Reports Vendor {RUN}"})
        made["buy"] = ok(201, "POST /api/purchases", body={
            "vendor_id": made["vendor"]["id"], "payment_type": "credit", "payment_status": "unpaid", "paid_on": None,
            "arrived_at": iso(datetime.now(UTC)),
            "lines": [{"item_id": made["item"]["id"], "pack_size": "500g", "quantity": 10, "cost_paise": 30000}],
        })
        batch_id = made["buy"]["batches"][0]["id"]
        item_id = made["item"]["id"]
        made["sale_full"] = ok(201, "POST /api/sales", body={
            "payment_mode": "cash", "lines": [{"item_id": item_id, "pack_size": "500g", "quantity": 2}],
        })
        made["sale_disc"] = ok(201, "POST /api/sales", body={
            "payment_mode": "upi",
            "lines": [{"item_id": item_id, "pack_size": "500g", "quantity": 3, "charged_price_paise": 40000}],
        })
        made["waste"] = ok(201, "POST /api/wastage", body={"batch_id": batch_id, "quantity": 1, "reason": "spoiled"})
        made["complaint"] = ok(201, "POST /api/complaints", body={
            "item_id": item_id, "batch_id": batch_id, "purchased_at": iso(datetime.now(UTC) - timedelta(minutes=5)),
            "description": f"check {RUN}",
        })

        after = report()

        def change(key: str) -> int:
            return after["summary"][key] - before["summary"][key]

        # Sales 90,000 + 1,20,000 = 2,10,000 charged. COGS 5 packs x 30,000. Wastage 1 pack x 30,000.
        assert change("sales_paise") == 210000 and change("cogs_paise") == 150000, after["summary"]
        assert change("wastage_paise") == 30000 and change("net_profit_paise") == 30000, after["summary"]
        assert change("discount_paise") == 15000 and change("sale_count") == 2 and change("packs_sold") == 5
        summary = after["summary"]
        assert summary["gross_profit_paise"] == summary["sales_paise"] - summary["cogs_paise"]
        assert summary["net_profit_paise"] == summary["gross_profit_paise"] - summary["wastage_paise"]
        assert after["by_mode"]["cash"] - before["by_mode"]["cash"] == 90000
        assert after["by_mode"]["upi"] - before["by_mode"]["upi"] == 120000

        today = after["by_day"][0]
        assert today["date"] == TODAY and len(after["by_day"]) == 1
        assert today["net_profit_paise"] - next(d for d in before["by_day"] if d["date"] == TODAY)["net_profit_paise"] == 30000

        row = next(r for r in after["items"] if r["item_id"] == item_id)
        assert row["packs_sold"] == 5 and row["sales_paise"] == 210000 and row["cogs_paise"] == 150000
        assert row["profit_paise"] == 30000 and row["discount_paise"] == 15000
        assert row["wastage_packs"] == 1 and row["wastage_paise"] == 30000, row

        discount = next(r for r in after["discounts"]["by_item"] if r["item_id"] == item_id)
        assert discount["lines"] == 1 and discount["discount_paise"] == 15000
        vendor = next(r for r in after["vendors"] if r["vendor_id"] == made["vendor"]["id"])
        assert vendor["packs_bought"] == 10 and vendor["wastage_packs"] == 1 and vendor["wastage_pct"] == 10.0
        assert vendor["complaints"] == 1, vendor

        week_start = (date.fromisoformat(TODAY) - timedelta(days=6)).isoformat()
        week = report(week_start, TODAY)
        assert [d["date"] for d in week["by_day"]] == [
            (date.fromisoformat(week_start) + timedelta(days=n)).isoformat() for n in range(7)
        ]

        # Voided sale and wastage drop out of every number.
        ok(200, "DELETE /api/sales/{id}", params={"id": made["sale_disc"]["id"]}, query={"version": "1"})
        ok(200, "DELETE /api/wastage/{id}", params={"id": made["waste"]["id"]}, query={"version": "1"})
        made.pop("sale_disc")
        made.pop("waste")
        voided = report()
        assert voided["summary"]["sales_paise"] - before["summary"]["sales_paise"] == 90000
        assert voided["summary"]["wastage_paise"] == before["summary"]["wastage_paise"]
        assert voided["summary"]["discount_paise"] == before["summary"]["discount_paise"]
    finally:
        cleanup(made)
    print(f"check_reports passed (run {RUN})")


if __name__ == "__main__":
    main()
