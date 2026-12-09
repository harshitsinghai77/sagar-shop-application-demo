"""Throwaway check for the M2 buy entry API against the real tables.
python -m scripts.check_purchases   (cleans up every item, vendor, buy, batch and audit record it creates)
"""

import faulthandler
import json
import logging
import _thread
import threading
import uuid
from datetime import UTC, date, datetime, timedelta

import scripts.local_server  # noqa: F401  sets the boto3 profile session and table names
from backend import db
from backend.app import lambda_handler
from backend.purchases import DELETED_MESSAGE, STOCK_USED_MESSAGE

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
HANG_LIMIT_SECONDS = 180


def _hang_watchdog() -> None:
    """Print every thread's stack, then raise KeyboardInterrupt in the main thread so finally cleans up."""
    faulthandler.dump_traceback(all_threads=True)
    _thread.interrupt_main()


watchdog = threading.Timer(HANG_LIMIT_SECONDS, _hang_watchdog)
watchdog.daemon = True
watchdog.start()
RUN = uuid.uuid4().hex[:6]
made: list[tuple[str, str]] = []  # (kind, id) for items, vendors and buys
batch_keys: list[str] = []  # id of every batch the run created
COST_WORDS = ("cost_paise", "total_paise")


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def shift(day: str, days: int) -> str:
    return (date.fromisoformat(day) + timedelta(days=days)).isoformat()


def call(route: str, *, role: str = "owner", params=None, query=None, body=None):
    event = {
        "routeKey": route,
        "pathParameters": params,
        "queryStringParameters": query,
        "body": json.dumps(body) if body is not None else None,
        "requestContext": {"authorizer": {"jwt": {"claims": {"username": f"check-{role}", "cognito:groups": f"[{role}]"}}}},
    }
    print(f"  {datetime.now(UTC):%H:%M:%S} call {route} as {role}", flush=True)
    result = lambda_handler(event, None)
    print(f"  {datetime.now(UTC):%H:%M:%S} -> {result['statusCode']}", flush=True)
    return result["statusCode"], json.loads(result["body"]), result["body"]


def has_costs(raw: str) -> bool:
    return any(word in raw for word in COST_WORDS)


def line(item, pack, quantity, cost, expiry=None):
    entry = {"item_id": item["id"], "pack_size": pack, "quantity": quantity, "cost_paise": cost}
    return entry | ({"expiry_date": expiry} if expiry else {})


def buy(lines, *, vendor, arrived=None, role="owner", **header):
    payload = {"vendor_id": vendor["id"], "payment_type": "credit", "payment_status": "unpaid", "paid_on": None}
    payload |= header | {"lines": lines}
    if arrived:
        payload["arrived_at"] = arrived
    status, body, raw = call("POST /api/purchases", role=role, body=payload)
    if status == 201:
        made.append(("PURCHASE", body["id"]))
        batch_keys.extend(b["id"] for b in body["batches"])
    return status, body, raw


def make(kind_route: str, body: dict) -> dict:
    status, saved, raw = call(kind_route, body=body)
    assert status == 201, saved
    made.append(("ITEM" if "items" in kind_route else "VENDOR", saved["id"]))
    return saved


def batch_ids(batches) -> list[str]:
    return [b["id"] for b in batches]


try:
    # Setup: two items (B is merged into A), two active vendors and one inactive vendor.
    pack_sizes = [{"size": "500g", "price_paise": 45000}, {"size": "250g", "price_paise": 23000}]
    item_a = make("POST /api/items", {"name": f"Check Barfi {RUN}", "category": "Check", "shelf_life_days": 10, "pack_sizes": pack_sizes})
    item_b = make("POST /api/items", {"name": f"Check Ladoo {RUN}", "category": "Check", "shelf_life_days": 10, "pack_sizes": pack_sizes, "confirm_similar": True})
    status, merged, raw = call("POST /api/items/{id}/merge", params={"id": item_b["id"]}, body={"into": item_a["id"], "version": 1})
    assert status == 200 and merged["merged_into"] == item_a["id"], merged
    vendor = make("POST /api/vendors", {"name": f"Check Vendor {RUN}"})
    vendor_two = make("POST /api/vendors", {"name": f"Check Vendor Two {RUN}"})
    off = make("POST /api/vendors", {"name": f"Check Old Vendor {RUN}"})
    status, off, raw = call("PUT /api/vendors/{id}", params={"id": off["id"]}, body={"name": off["name"], "active": False, "version": 1})
    assert status == 200 and off["active"] is False, off

    now = datetime.now(UTC)
    arrived = now - timedelta(hours=2)
    arrived_date = db.ist_date(iso(arrived))

    # 1. Owner creates a two-line buy: one explicit expiry, one default expiry.
    status, p1, raw = buy(
        [line(item_a, "500g", 20, 42000, expiry=shift(arrived_date, 40)), line(item_a, "250g", 5, 12000)],
        vendor=vendor,
        arrived=iso(arrived),
        bill_number=f"CHK-{RUN}",
    )
    assert status == 201, p1
    assert p1["total_paise"] == 900000, p1["total_paise"]
    assert p1["arrived_at"] == iso(arrived) and p1["arrival_date"] == arrived_date
    assert [entry["line_total_paise"] for entry in p1["lines"]] == [840000, 60000]
    assert p1["lines"][0]["expiry_date"] == shift(arrived_date, 40)
    assert p1["lines"][1]["expiry_date"] == shift(arrived_date, 10), "default is arrival date plus shelf life"
    assert len(p1["batches"]) == 2
    for batch, entry in zip(p1["batches"], p1["lines"]):
        assert batch["quantity_left"] == batch["quantity"] == entry["quantity"]
        assert batch["id"] == entry["batch_id"]
        assert batch["vendor_name"] == vendor["name"] and batch["deleted"] is False

    # 1b. Paid without paid_on defaults paid_on to the arrival day.
    status, p2, raw = buy([line(item_a, "500g", 1, 1000)], vendor=vendor, payment_status="paid")
    assert status == 201 and p2["paid_on"] == p2["arrival_date"], p2

    # An older buy of the same item and pack, for the oldest-first check and unpaid totals.
    status, p_old, raw = buy([line(item_a, "500g", 3, 1000)], vendor=vendor, arrived=iso(now - timedelta(days=3)))
    assert status == 201 and p_old["payment_status"] == "unpaid", p_old

    # 2. Staff read: no cost fields anywhere in the body.
    status, staff_view, raw = call("GET /api/purchases/{id}", role="staff", params={"id": p1["id"]})
    assert status == 200 and not has_costs(raw), raw
    assert len(staff_view["batches"]) == 2 and "expiry_date" in staff_view["batches"][0]
    status, staff_batches, raw = call("GET /api/batches", role="staff", query={"item_id": item_a["id"], "pack_size": "500g"})
    assert status == 200 and not has_costs(raw), raw
    assert p1["batches"][0]["id"] in batch_ids(staff_batches["batches"])

    # 3. Validation: each bad request is refused with a readable message and writes nothing.
    future = iso(now + timedelta(hours=1))
    cases = [
        ("pack size not sold", buy([line(item_a, "1kg", 1, 100)], vendor=vendor), "is sold in"),
        ("quantity zero", buy([line(item_a, "500g", 0, 100)], vendor=vendor), "quantity must be between 1 and 10000"),
        ("cost too high", buy([line(item_a, "500g", 1, 10_000_001)], vendor=vendor), "cost_paise must be between 1 and 10000000"),
        ("unknown vendor", buy([line(item_a, "500g", 1, 100)], vendor={"id": uuid.uuid4().hex}), "vendor not found"),
        ("inactive vendor", buy([line(item_a, "500g", 1, 100)], vendor=off), "is inactive"),
        ("unknown item", buy([{"item_id": uuid.uuid4().hex, "pack_size": "500g", "quantity": 1, "cost_paise": 100}], vendor=vendor), "line 1: item not found"),
        ("merged item", buy([line(item_b, "500g", 1, 100)], vendor=vendor), "was merged into"),
        ("arrived in the future", buy([line(item_a, "500g", 1, 100)], vendor=vendor, arrived=future), "in the future"),
        ("arrived without time zone", buy([line(item_a, "500g", 1, 100)], vendor=vendor, arrived="2026-12-09T09:00:00"), "time zone"),
        ("expiry before arrival", buy([line(item_a, "500g", 1, 100, expiry=shift(arrived_date, -1))], vendor=vendor, arrived=iso(arrived)), "before the arrival date"),
        ("unpaid with paid_on", buy([line(item_a, "500g", 1, 100)], vendor=vendor, paid_on=arrived_date), "must be empty while the buy is unpaid"),
        ("41 lines", buy([line(item_a, "500g", 1, 100)] * 41, vendor=vendor), "at most 40 lines"),
    ]
    for name, (status, body, _), message in cases:
        assert status == 400 and message in body["error"], (name, status, body)

    # 4. Oldest first for one item and pack size (the older buy has the earlier arrival).
    status, owner_batches, raw = call("GET /api/batches", query={"item_id": item_a["id"], "pack_size": "500g"})
    assert status == 200 and owner_batches["batches"], owner_batches
    ids = batch_ids(owner_batches["batches"])
    assert ids.index(p_old["batches"][0]["id"]) < ids.index(p1["batches"][0]["id"]), "oldest must come first"
    assert owner_batches["batches"] == sorted(owner_batches["batches"], key=lambda b: (b["arrived_at"], b["id"]))
    assert all(b["pack_size"] == "500g" and b["quantity_left"] > 0 for b in owner_batches["batches"])
    assert p1["batches"][1]["id"] not in ids, "the 250g batch must not show under 500g"

    # 5. Mark paid, then edit the bill number, then a stale version is refused.
    status, paid, raw = call(
        "PUT /api/purchases/{id}",
        params={"id": p1["id"]},
        body={"version": 1, "bill_number": f"CHK-{RUN}", "payment_type": "credit", "payment_status": "paid", "paid_on": arrived_date},
    )
    assert status == 200 and paid["version"] == 2 and paid["payment_status"] == "paid", paid
    status, edited, raw = call(
        "PUT /api/purchases/{id}",
        params={"id": p1["id"]},
        body={"version": 2, "bill_number": f"CHK-{RUN}-2", "payment_type": "credit", "payment_status": "paid", "paid_on": arrived_date},
    )
    assert status == 200 and edited["bill_number"] == f"CHK-{RUN}-2", edited
    status, stale, raw = call(
        "PUT /api/purchases/{id}",
        params={"id": p1["id"]},
        body={"version": 1, "bill_number": "stale", "payment_type": "credit", "payment_status": "unpaid", "paid_on": None},
    )
    assert status == 409, stale
    # 5b. An update that omits bill_number and paid_on keeps both stored values.
    status, kept_src, raw = buy([line(item_a, "500g", 1, 100)], vendor=vendor, payment_status="paid", paid_on=shift(arrived_date, 1), bill_number=f"CHK-{RUN}-3")
    assert status == 201 and kept_src["paid_on"] == shift(arrived_date, 1), kept_src
    status, kept, raw = call("PUT /api/purchases/{id}", params={"id": kept_src["id"]}, body={"version": 1, "payment_type": "credit", "payment_status": "paid"})
    assert status == 200 and kept["bill_number"] == f"CHK-{RUN}-3" and kept["paid_on"] == shift(arrived_date, 1), kept
    status, hist, raw = call("GET /api/history/{kind}/{id}", role="staff", params={"kind": "purchase", "id": p1["id"]})
    assert status == 200 and [h["action"] for h in hist["history"]] == ["update", "mark_paid", "create"], hist
    assert "cost_paise" not in raw and "total_paise" not in raw, "staff history must not show costs"

    # 6a. Delete refused when stock was used: simulate a sale by lowering quantity_left directly.
    status, p3, raw = buy([line(item_a, "500g", 4, 1000)], vendor=vendor)
    assert status == 201, p3
    used = p3["batches"][0]
    db.table("BATCH").update_item(
        Key={"id": used["id"]},
        UpdateExpression="SET quantity_left = :q",
        ExpressionAttributeValues={":q": 3},
    )
    status, body, raw = call("DELETE /api/purchases/{id}", params={"id": p3["id"]}, query={"version": "1"})
    assert status == 409 and body["error"] == STOCK_USED_MESSAGE, body
    status, still, raw = call("GET /api/purchases/{id}", params={"id": p3["id"]})
    assert still["deleted"] is False and still["batches"][0]["deleted"] is False, still

    # 6b. Delete an untouched buy: purchase and batches soft-deleted, batches leave the stock list.
    status, p4, raw = buy([line(item_a, "250g", 2, 1000)], vendor=vendor)
    assert status == 201, p4
    status, gone, raw = call("DELETE /api/purchases/{id}", params={"id": p4["id"]}, query={"version": "1"})
    assert status == 200 and gone["deleted"] is True, gone
    status, after, raw = call("GET /api/purchases/{id}", params={"id": p4["id"]})
    assert all(b["deleted"] is True and b["quantity_left"] == 0 for b in after["batches"]), after["batches"]
    status, stock, raw = call("GET /api/batches", query={"item_id": item_a["id"], "pack_size": "250g"})
    assert p4["batches"][0]["id"] not in batch_ids(stock["batches"])
    status, body, raw = call("DELETE /api/purchases/{id}", params={"id": p4["id"]}, query={"version": "2"})
    assert status == 409 and "already deleted" in body["error"], body
    status, body, raw = call("PUT /api/purchases/{id}", params={"id": p4["id"]}, body={"version": 2, "payment_type": "credit", "payment_status": "unpaid"})
    assert status == 409 and body["error"] == DELETED_MESSAGE, body
    status, body, raw = call("DELETE /api/purchases/{id}", params={"id": p3["id"]})
    assert status == 400, body
    status, hist, raw = call("GET /api/history/{kind}/{id}", params={"kind": "purchase", "id": p4["id"]})
    assert hist["history"][0]["action"] == "delete", hist

    # 7. Buy list: default range, vendor filter, deleted filter, unpaid total, staff view.
    status, staff_create, raw = buy([line(item_a, "500g", 1, 500)], vendor=vendor_two, role="staff")
    assert status == 201 and not has_costs(raw), raw
    status, listing, raw = call("GET /api/purchases")
    assert status == 200
    ids = [p["id"] for p in listing["purchases"]]
    assert {p1["id"], p2["id"], p_old["id"], staff_create["id"]} <= set(ids), "default range is the last 30 days"
    assert p4["id"] not in ids, "deleted buys are hidden by default"
    arrivals = [p["arrived_at"] for p in listing["purchases"]]
    assert arrivals == sorted(arrivals, reverse=True), "newest arrival first"
    expected_unpaid = sum(p["total_paise"] for p in listing["purchases"] if not p["deleted"] and p["payment_status"] == "unpaid")
    assert listing["unpaid_total_paise"] == expected_unpaid and expected_unpaid >= 3000
    status, with_deleted, raw = call("GET /api/purchases", query={"include_deleted": "true"})
    assert p4["id"] in [p["id"] for p in with_deleted["purchases"]]
    status, by_vendor, raw = call("GET /api/purchases", query={"vendor_id": vendor["id"]})
    assert by_vendor["purchases"] and all(p["vendor_id"] == vendor["id"] for p in by_vendor["purchases"])
    assert staff_create["id"] not in [p["id"] for p in by_vendor["purchases"]]
    status, one_day, raw = call("GET /api/purchases", query={"from": arrived_date, "to": arrived_date})
    one_day_ids = [p["id"] for p in one_day["purchases"]]
    assert p1["id"] in one_day_ids and p_old["id"] not in one_day_ids, "from and to are inclusive IST dates"
    status, staff_list, raw = call("GET /api/purchases", role="staff")
    assert status == 200 and "unpaid_total_paise" not in staff_list and not has_costs(raw), "staff list must hide costs"
    assert call("GET /api/purchases", query={"from": "2026-06-10", "to": "2026-06-01"})[0] == 400
    assert call("GET /api/purchases", query={"from": "2020-01-01", "to": arrived_date})[0] == 400

    print("buy entry checks passed")
finally:
    watchdog.cancel()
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
    for batch_id in batch_keys:
        attempt(f"batch {batch_id}", lambda b=batch_id: db.table("BATCH").delete_item(Key={"id": b}))
    print(f"cleaned up {len(made)} entries and {len(batch_keys)} batches; cleanup failures: {failures or 'none'}")
    if failures:
        raise SystemExit("cleanup incomplete, see the list above")
