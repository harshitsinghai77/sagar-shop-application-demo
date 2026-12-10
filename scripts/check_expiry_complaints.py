"""Throwaway check for M5 expiry alerts, discount marks, expired-stock rules and complaints against the real tables.
python -m scripts.check_expiry_complaints   (cleans up every item, vendor, buy, batch, sale, complaint and audit record it creates)
"""

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta, timezone

import scripts.local_server  # noqa: F401  sets the boto3 profile session and table names
from backend import db
from backend.app import lambda_handler

logging.basicConfig(level=logging.WARNING)
IST = timezone(timedelta(hours=5, minutes=30))
LEVELS = ("expired", "final", "first")
RUN = uuid.uuid4().hex[:6]
made: list[tuple[str, str]] = []  # (table kind, id) for every record the run creates
now = datetime.now(UTC)
today = datetime.now(IST).date()


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def ago(days: int) -> str:
    return iso(now - timedelta(days=days))


def day(offset: int) -> str:
    """IST calendar date, offset days from today."""
    return (today + timedelta(days=offset)).isoformat()


def call(route: str, *, role: str = "owner", params=None, query=None, body=None):
    event = {
        "routeKey": route,
        "pathParameters": params,
        "queryStringParameters": query,
        "body": json.dumps(body) if body is not None else None,
        "requestContext": {"authorizer": {"jwt": {"claims": {"username": f"check-{role}", "cognito:groups": f"[{role}]"}}}},
    }
    result = lambda_handler(event, None)
    return result["statusCode"], json.loads(result["body"])


def make(route: str, body: dict) -> dict:
    status, saved = call(route, body=body)
    assert status == 201, saved
    made.append(("ITEM" if "items" in route else "VENDOR", saved["id"]))
    return saved


def buy(item: dict, vendor: dict, arrived_days: int, *lines: tuple[int, int | None]) -> list[dict]:
    """One buy of 500g lines. Each line is (quantity, expiry offset in days from today, or None for the shelf-life default)."""
    body_lines = []
    for quantity, offset in lines:
        line = {"item_id": item["id"], "pack_size": "500g", "quantity": quantity, "cost_paise": 30000}
        if offset is not None:
            line["expiry_date"] = day(offset)
        body_lines.append(line)
    status, saved = call(
        "POST /api/purchases",
        body={
            "vendor_id": vendor["id"],
            "payment_type": "credit",
            "payment_status": "unpaid",
            "paid_on": None,
            "arrived_at": ago(arrived_days),
            "lines": body_lines,
        },
    )
    assert status == 201, saved
    made.append(("PURCHASE", saved["id"]))
    made.extend(("BATCH", batch["id"]) for batch in saved["batches"])
    return saved["batches"]


def stock_row(item_id: str) -> dict | None:
    status, body = call("GET /api/stock")
    assert status == 200, body
    rows = [r for r in body["stock"] if r["item_id"] == item_id and r["pack_size"] == "500g"]
    return rows[0] if rows else None


def batch_left(batch_id: str) -> int:
    return int(db.table("BATCH").get_item(Key={"id": batch_id}, ConsistentRead=True)["Item"]["quantity_left"])


try:
    # Setup: item X (30-day shelf life, first alert at 15 days, final alert 1 day before expiry), item Y, one vendor.
    rules = {"shelf_life_days": 30, "first_alert_pct": 50, "second_alert_days": 1, "category": "Check"}
    pack_sizes = [{"size": "500g", "price_paise": 45000}]
    x = make("POST /api/items", {"name": f"Check Expiry {RUN}", "pack_sizes": pack_sizes, **rules})
    y = make("POST /api/items", {"name": f"Check Expiry Other {RUN}", "pack_sizes": pack_sizes, "confirm_similar": True, **rules})
    vendor = make("POST /api/vendors", {"name": f"Check Expiry Vendor {RUN}"})

    # Batches of X: A expired (2 days ago), B expires tomorrow (final), C is 20 days old (first alert), D is fresh.
    # The expiry date may not be before the arrival date, so each buy arrives before its batches expire.
    (a,) = buy(x, vendor, 5, (4, -2))
    (d,) = buy(x, vendor, 5, (6, 25))
    (b,) = buy(x, vendor, 10, (2, 1))
    (c,) = buy(x, vendor, 20, (3, 10))
    (o,) = buy(y, vendor, 1, (1, None))  # item Y, used to check that a complaint must link to its own item
    ours = {a["id"], b["id"], c["id"], d["id"], o["id"]}

    # 1. Alerts: levels, most urgent first, and exact fields.
    status, feed = call("GET /api/expiry", role="staff")
    assert status == 200, feed
    assert set(feed["counts"]) == set(LEVELS)
    for level in LEVELS:
        assert feed["counts"][level] == sum(alert["level"] == level for alert in feed["alerts"]), feed["counts"]
    ranks = [LEVELS.index(alert["level"]) for alert in feed["alerts"]]
    assert ranks == sorted(ranks), "most urgent first"
    listed = [alert for alert in feed["alerts"] if alert["batch_id"] in ours]
    assert [(row["batch_id"], row["level"], row["days_left"]) for row in listed] == [
        (a["id"], "expired", -2),
        (b["id"], "final", 1),
        (c["id"], "first", 10),
    ], listed
    assert listed[0] == {
        "batch_id": a["id"], "item_id": x["id"], "item_name": x["name"], "pack_size": "500g",
        "vendor_name": vendor["name"], "arrived_at": a["arrived_at"], "expiry_date": day(-2), "packs_left": 4,
        "level": "expired", "days_left": -2, "discount_marked": False,
    }, listed[0]

    # 2. Mark and clear a discount as staff. The batch is updated, not replaced: quantity_left is unchanged.
    status, marked = call("PUT /api/batches/{id}/discount", role="staff", params={"id": b["id"]}, body={"discount_marked": True})
    assert status == 200 and marked["discount_marked"] is True and marked["version"] == 2, marked
    assert marked["quantity_left"] == 2 and "cost_paise" not in marked, "staff get no cost"
    assert batch_left(b["id"]) == 2
    status, feed = call("GET /api/expiry")
    assert next(r for r in feed["alerts"] if r["batch_id"] == b["id"])["discount_marked"] is True
    assert call("PUT /api/batches/{id}/discount", params={"id": b["id"]}, body={"discount_marked": "yes"})[0] == 400
    assert call("PUT /api/batches/{id}/discount", params={"id": uuid.uuid4().hex}, body={"discount_marked": True})[0] == 404
    status, cleared = call("PUT /api/batches/{id}/discount", params={"id": b["id"]}, body={"discount_marked": False})
    assert status == 200 and cleared["discount_marked"] is False and cleared["version"] == 3, cleared
    status, hist = call("GET /api/history/{kind}/{id}", role="staff", params={"kind": "batch", "id": b["id"]})
    assert [h["action"] for h in hist["history"]] == ["clear_discount", "mark_discount"], hist
    assert all("cost_paise" not in h["new"] for h in hist["history"]), "staff history has no cost"
    status, owner_hist = call("GET /api/history/{kind}/{id}", params={"kind": "batch", "id": b["id"]})
    assert owner_hist["history"][0]["new"]["cost_paise"] == 30000, "owner history keeps cost"

    # 3. Sell 11 packs: the expired batch A (4 packs) is skipped, and the oldest arrival goes first.
    row = stock_row(x["id"])
    assert row == {"item_id": x["id"], "pack_size": "500g", "packs_left": 11, "expired_packs": 4}, row
    status, sold = call("POST /api/sales", body={"payment_mode": "cash", "lines": [{"item_id": x["id"], "pack_size": "500g", "quantity": 11}]})
    assert status == 201, sold
    made.append(("SALE", sold["id"]))
    assert sold["lines"][0]["allocations"] == [
        {"batch_id": c["id"], "quantity": 3},
        {"batch_id": b["id"], "quantity": 2},
        {"batch_id": d["id"], "quantity": 6},
    ], sold["lines"][0]
    status, short = call("POST /api/sales", body={"payment_mode": "cash", "lines": [{"item_id": x["id"], "pack_size": "500g", "quantity": 1}]})
    assert status == 409 and short["stock"]["packs_left"] == 0 and "Only 0 packs" in short["error"], short
    assert stock_row(x["id"]) == {"item_id": x["id"], "pack_size": "500g", "packs_left": 0, "expired_packs": 4}
    status, stock_body = call("GET /api/stock")
    assert x["id"] in stock_body["low"], "no sellable packs: listed as out"
    status, feed = call("GET /api/expiry")
    assert {r["batch_id"]: r["level"] for r in feed["alerts"] if r["batch_id"] in ours} == {a["id"]: "expired"}, "expired stock stays until wasted"

    # 4. Complaints: batch choices at a time, create, validation, lists, resolve and reopen.
    status, found = call("GET /api/complaints/batches", query={"item_id": x["id"]})
    assert status == 200, found
    assert [r["id"] for r in found["batches"]] == [d["id"], b["id"], c["id"]], "newest arrival first; expired A left out"
    assert set(found["batches"][0]) == {"id", "pack_size", "arrived_at", "expiry_date", "vendor_id", "vendor_name", "quantity", "quantity_left"}
    status, past = call("GET /api/complaints/batches", query={"item_id": x["id"], "at": ago(15)})
    assert [r["id"] for r in past["batches"]] == [c["id"]], "on sale 15 days ago: only C had arrived"
    assert call("GET /api/complaints/batches", query={})[0] == 400

    status, k1 = call("POST /api/complaints", role="staff", body={
        "item_id": x["id"], "purchased_at": iso(now - timedelta(hours=1)), "description": "Sweet was stale",
        "customer_name": "Ravi Patel", "customer_phone": "+91 98765 43210", "batch_id": c["id"],
    })
    assert status == 201, k1
    made.append(("COMPLAINT", k1["id"]))
    assert k1["status"] == "open" and k1["batch_id"] == c["id"] and k1["pack_size"] == "500g", k1
    assert k1["vendor_id"] == vendor["id"] and k1["vendor_name"] == vendor["name"] and k1["batch_arrived_at"] == c["arrived_at"], k1
    assert k1["resolution_note"] == "" and k1["resolved_at"] is None and k1["purchase_date"] == db.ist_date(k1["purchased_at"]), k1

    base = {"item_id": x["id"], "purchased_at": iso(now), "description": "Test"}
    rejected = [
        ("empty description", {**base, "description": " "}, "description is required"),
        ("bad phone", {**base, "customer_phone": "call me"}, "customer_phone must be a phone number"),
        ("batch of another item", {**base, "batch_id": o["id"]}, "batch not found for this item"),
        ("bought 61 days ago", {**base, "purchased_at": ago(61)}, "60 days in the past"),
        ("unknown item", {**base, "item_id": uuid.uuid4().hex}, "item not found"),
    ]
    for name, body, message in rejected:
        status, err = call("POST /api/complaints", body=body)
        assert status == 400 and message in err["error"], (name, err)

    status, k2 = call("POST /api/complaints", body={"item_id": x["id"], "purchased_at": iso(now - timedelta(hours=2)), "description": "Wrong weight"})
    assert status == 201 and k2["batch_id"] is None and k2["customer_phone"] == "" and k2["customer_name"] == "", k2
    made.append(("COMPLAINT", k2["id"]))

    status, listed = call("GET /api/complaints", query={"item_id": x["id"]})
    assert [r["id"] for r in listed["complaints"]] == [k2["id"], k1["id"]], "newest first"
    assert listed["counts"] == {"open": 2, "resolved": 0}, listed["counts"]
    status, by_vendor = call("GET /api/complaints", query={"vendor_id": vendor["id"]})
    assert [r["id"] for r in by_vendor["complaints"]] == [k1["id"]], "K2 has no batch, so no vendor"
    status, by_batch = call("GET /api/complaints", query={"batch_id": c["id"]})
    assert [r["id"] for r in by_batch["complaints"]] == [k1["id"]]
    status, resolved_only = call("GET /api/complaints", query={"item_id": x["id"], "status": "resolved"})
    assert resolved_only["complaints"] == [] and resolved_only["counts"] == {"open": 2, "resolved": 0}, resolved_only
    assert call("GET /api/complaints", query={"status": "closed"})[0] == 400

    status, body = call("PUT /api/complaints/{id}", params={"id": k1["id"]}, body={"version": 1, "status": "resolved"})
    assert status == 400 and "resolution note is required" in body["error"], body
    status, resolved = call("PUT /api/complaints/{id}", params={"id": k1["id"]}, body={"version": 1, "status": "resolved", "resolution_note": "Refunded Rs 450"})
    assert status == 200 and resolved["status"] == "resolved" and resolved["resolved_by"] == "check-owner", resolved
    assert resolved["resolution_note"] == "Refunded Rs 450" and resolved["resolved_at"] and resolved["version"] == 2, resolved
    assert call("PUT /api/complaints/{id}", params={"id": k1["id"]}, body={"version": 1, "status": "open"})[0] == 409, "stale version"
    status, reopened = call("PUT /api/complaints/{id}", params={"id": k1["id"]}, body={"version": 2, "status": "open"})
    assert status == 200 and reopened["status"] == "open" and reopened["resolution_note"] == "", reopened
    assert reopened["resolved_at"] is None and reopened["resolved_by"] is None and reopened["version"] == 3, reopened
    status, edited = call("PUT /api/complaints/{id}", params={"id": k1["id"]}, body={"version": 3, "description": "Sweet was stale, confirmed", "batch_id": ""})
    assert status == 200 and edited["status"] == "open" and edited["batch_id"] is None and edited["pack_size"] is None, edited
    assert edited["description"] == "Sweet was stale, confirmed" and edited["customer_name"] == "Ravi Patel", "omitted fields keep their values"
    status, hist = call("GET /api/history/{kind}/{id}", role="staff", params={"kind": "complaint", "id": k1["id"]})
    assert [h["action"] for h in hist["history"]] == ["update", "reopen", "resolve", "create"], hist
    status, single = call("GET /api/complaints/{id}", role="staff", params={"id": k1["id"]})
    assert status == 200 and single["description"] == "Sweet was stale, confirmed", single
    assert call("GET /api/complaints/{id}", params={"id": uuid.uuid4().hex})[0] == 404

    print("expiry and complaints checks passed")
finally:
    failures: list[str] = []

    def attempt(label: str, action) -> None:
        try:
            action()
        except Exception as error:  # keep cleaning the rest even if one delete fails
            failures.append(f"{label}: {error}")

    for kind, entity_id in made:
        for record in db.history(kind, entity_id):
            attempt(f"audit {kind} {entity_id}", lambda r=record: db.table("AUDIT").delete_item(Key={"pk": f"{kind}#{entity_id}", "sk": r["sk"]}))
            attempt(f"audit day {kind} {entity_id}", lambda r=record: db.table("AUDIT").delete_item(Key={"pk": f"DAY#{db.ist_date(r['at'])}", "sk": r["sk"]}))
        attempt(f"{kind} {entity_id}", lambda k=kind, i=entity_id: db.table(k).delete_item(Key={"id": i}))
    print(f"cleaned up {len(made)} records; cleanup failures: {failures or 'none'}")
    if failures:
        raise SystemExit("cleanup incomplete, see the list above")
