"""Throwaway check for the M3 sell API against the real tables.
python -m scripts.check_sales   (cleans up every item, vendor, buy, batch, sale and audit record it creates)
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
from backend.sales import ALREADY_VOIDED_MESSAGE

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
made: list[tuple[str, str]] = []  # (kind, id) for items, vendors, buys and sales
batch_keys: list[str] = []  # id of every batch the run created


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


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


def make(route: str, body: dict) -> dict:
    status, saved, raw = call(route, body=body)
    assert status == 201, saved
    made.append(("ITEM" if "items" in route else "VENDOR", saved["id"]))
    return saved


def buy(item, pack, quantity, cost, vendor, arrived: datetime) -> dict:
    payload = {
        "vendor_id": vendor["id"],
        "payment_type": "credit",
        "payment_status": "unpaid",
        "paid_on": None,
        "arrived_at": iso(arrived),
        "lines": [{"item_id": item["id"], "pack_size": pack, "quantity": quantity, "cost_paise": cost}],
    }
    status, saved, raw = call("POST /api/purchases", body=payload)
    assert status == 201, saved
    made.append(("PURCHASE", saved["id"]))
    batch_keys.extend(b["id"] for b in saved["batches"])
    return saved["batches"][0]


def sale(role: str = "owner", **body):
    return call("POST /api/sales", role=role, body=body)


def batch_left(batch_id: str) -> int:
    return int(db.table("BATCH").get_item(Key={"id": batch_id}, ConsistentRead=True)["Item"]["quantity_left"])


def line(item, quantity, pack="500g", **extra) -> dict:
    return {"item_id": item["id"], "pack_size": pack, "quantity": quantity} | extra


def stock_of(item) -> int | None:
    """packs_left for this item's 500g from /api/stock, or None when the item has no stock row."""
    status, body, raw = call("GET /api/stock")
    assert status == 200, body
    rows = [r for r in body["stock"] if r["item_id"] == item["id"] and r["pack_size"] == "500g"]
    return rows[0]["packs_left"] if rows else None


try:
    # Setup: one item (500g at Rs 450, 250g at Rs 230), one vendor, two buys of the same pack.
    pack_sizes = [{"size": "500g", "price_paise": 45000}, {"size": "250g", "price_paise": 23000}]
    item = make("POST /api/items", {"name": f"Check Kaju {RUN}", "category": "Check", "shelf_life_days": 10, "pack_sizes": pack_sizes})
    vendor = make("POST /api/vendors", {"name": f"Check Vendor {RUN}"})
    now = datetime.now(UTC)
    today = db.ist_date(iso(now))

    # The newer batch is bought first, so the oldest-first check cannot pass by creation order.
    newer = buy(item, "500g", 5, 30000, vendor, now - timedelta(hours=1))
    older = buy(item, "500g", 4, 30000, vendor, now - timedelta(days=3))
    assert stock_of(item) == 9, "5 + 4 packs in stock"

    # 1. Owner sells 6 packs at standard price: 4 from the older batch, then 2 from the newer one.
    status, first, raw = sale(payment_mode="upi", lines=[line(item, 6)])
    assert status == 201, first
    made.append(("SALE", first["id"]))
    assert first["payment_mode"] == "upi" and first["deleted"] is False and first["version"] == 1, first
    assert first["total_paise"] == 6 * 45000 and first["discount_paise"] == 0, first
    assert first["sold_at"] <= first["created_at"] and first["sale_date"] == today, first
    got = first["lines"][0]
    assert got["standard_price_paise"] == 45000 and got["charged_price_paise"] == 45000, got
    assert got["line_total_paise"] == 270000 and got["allocations"] == [
        {"batch_id": older["id"], "quantity": 4},
        {"batch_id": newer["id"], "quantity": 2},
    ], got
    assert batch_left(older["id"]) == 0 and batch_left(newer["id"]) == 3
    assert stock_of(item) == 3

    # 2. Discounted sale of 1 pack: both prices and the discount are stored (SELL-2, SELL-3).
    status, discounted, raw = sale(payment_mode="cash", lines=[line(item, 1, charged_price_paise=40000)])
    assert status == 201, discounted
    made.append(("SALE", discounted["id"]))
    disc_line = discounted["lines"][0]
    assert disc_line["standard_price_paise"] == 45000 and disc_line["charged_price_paise"] == 40000, disc_line
    assert discounted["discount_paise"] == 5000 and discounted["total_paise"] == 40000, discounted
    assert disc_line["allocations"] == [{"batch_id": newer["id"], "quantity": 1}] and batch_left(newer["id"]) == 2

    # 3. Selling more than is left is refused with the message and the stock (SELL-7). Nothing is written.
    status, short, raw = sale(payment_mode="cash", lines=[line(item, 1), line(item, 2)])
    assert status == 409 and short["error"] == f"Only 2 packs of Check Kaju {RUN} 500g left.", short
    assert short["stock"] == {"item_id": item["id"], "pack_size": "500g", "packs_left": 2}, short
    assert batch_left(newer["id"]) == 2 and stock_of(item) == 2

    # 4. Staff sell two lines from the same batch in one bill (merged batch update), card payment.
    status, staff_sale, raw = sale(role="staff", payment_mode="card", lines=[line(item, 1), line(item, 1, charged_price_paise=40000)])
    assert status == 201, staff_sale
    made.append(("SALE", staff_sale["id"]))
    assert [ln["allocations"] for ln in staff_sale["lines"]] == [
        [{"batch_id": newer["id"], "quantity": 1}],
        [{"batch_id": newer["id"], "quantity": 1}],
    ], staff_sale
    assert staff_sale["total_paise"] == 85000 and staff_sale["discount_paise"] == 5000
    assert batch_left(newer["id"]) == 0 and stock_of(item) is None, "sold out: no stock row"
    status, body, raw = sale(payment_mode="cash", lines=[line(item, 1)])
    assert status == 409 and body["stock"]["packs_left"] == 0 and "Only 0 packs" in body["error"], body

    # 5. Staff can read the sale but cannot void it (403). The owner voids it.
    status, body, raw = call("DELETE /api/sales/{id}", role="staff", params={"id": first["id"]}, query={"version": "1"})
    assert status == 403 and body["error"] == "owner only", body
    assert batch_left(older["id"]) == 0 and batch_left(newer["id"]) == 0

    status, voided, raw = call("DELETE /api/sales/{id}", params={"id": first["id"]}, query={"version": "1"})
    assert status == 200 and voided["deleted"] is True and voided["version"] == 2, voided
    assert voided["lines"] == first["lines"], "the voided sale keeps its lines"
    assert batch_left(older["id"]) == 4 and batch_left(newer["id"]) == 2, "packs return to the same batches"
    assert stock_of(item) == 6
    status, body, raw = call("DELETE /api/sales/{id}", params={"id": first["id"]}, query={"version": "2"})
    assert status == 409 and body["error"] == ALREADY_VOIDED_MESSAGE, body
    assert batch_left(older["id"]) == 4 and batch_left(newer["id"]) == 2, "a second void changes nothing"
    status, body, raw = call("DELETE /api/sales/{id}", params={"id": discounted["id"]}, query={"version": "9"})
    assert status == 409, body

    # 6. A late sale keeps the real sale time and the entry time apart (SELL-6). It takes the oldest batch first.
    sold_late = now - timedelta(days=2)
    status, late, raw = sale(payment_mode="cash", sold_at=iso(sold_late), lines=[line(item, 1)])
    assert status == 201, late
    made.append(("SALE", late["id"]))
    assert late["sold_at"] == iso(sold_late) and late["sale_date"] == db.ist_date(iso(sold_late)), late
    assert late["created_at"] > late["sold_at"] and late["created_at"][:10] == iso(now)[:10], late
    assert late["lines"][0]["allocations"] == [{"batch_id": older["id"], "quantity": 1}]
    assert stock_of(item) == 5

    # 7. Sales list: totals exclude voided sales, the discounted filter, and the late sale on its own day.
    status, listing, raw = call("GET /api/sales", role="staff")
    assert status == 200, listing
    ids = [s["id"] for s in listing["sales"]]
    assert discounted["id"] in ids and staff_sale["id"] in ids and first["id"] not in ids, "voided sales are hidden"
    assert late["id"] not in ids, "the late sale is on its own IST day"
    assert [s["sold_at"] for s in listing["sales"]] == sorted((s["sold_at"] for s in listing["sales"]), reverse=True)
    status, everything, raw = call("GET /api/sales", query={"include_deleted": "true"})
    assert first["id"] in [s["id"] for s in everything["sales"]] and everything["totals"] == listing["totals"]
    live = [s for s in listing["sales"] if not s["deleted"]]
    totals = listing["totals"]
    assert totals["count"] == len(live)
    assert totals["total_paise"] == sum(s["total_paise"] for s in live)
    assert totals["discount_paise"] == sum(s["discount_paise"] for s in live)
    assert totals["by_mode"] == {m: sum(s["total_paise"] for s in live if s["payment_mode"] == m) for m in ("cash", "upi", "card")}
    status, discounts, raw = call("GET /api/sales", query={"discounted": "true"})
    mine = [s["id"] for s in discounts["sales"]]
    assert discounted["id"] in mine and staff_sale["id"] in mine and first["id"] not in mine
    assert all(s["discount_paise"] > 0 for s in discounts["sales"])
    status, one_day, raw = call("GET /api/sales", query={"from": db.ist_date(iso(sold_late)), "to": db.ist_date(iso(sold_late))})
    assert late["id"] in [s["id"] for s in one_day["sales"]]
    status, single, raw = call("GET /api/sales/{id}", role="staff", params={"id": late["id"]})
    assert status == 200 and single["id"] == late["id"] and single["lines"][0]["item_name"] == f"Check Kaju {RUN}", single
    assert call("GET /api/sales/{id}", params={"id": uuid.uuid4().hex})[0] == 404
    status, hist, raw = call("GET /api/history/{kind}/{id}", role="staff", params={"kind": "sale", "id": first["id"]})
    assert status == 200 and [h["action"] for h in hist["history"]] == ["void", "create"], hist
    assert call("GET /api/sales", query={"from": "2026-06-10", "to": "2026-06-01"})[0] == 400

    # 8. Validation: bad input is refused and writes nothing.
    future = iso(now + timedelta(hours=1))
    checks = [
        ("bad payment mode", sale(payment_mode="wallet", lines=[line(item, 1)]), "payment_mode must be one of cash, upi, card"),
        ("bad pack size", sale(payment_mode="cash", lines=[line(item, 1, pack="1kg")]), "is sold in 250g, 500g, not 1kg"),
        ("sold_at in the future", sale(payment_mode="cash", sold_at=future, lines=[line(item, 1)]), "in the future"),
        ("more than 30 lines", sale(payment_mode="cash", lines=[line(item, 1)] * 31), "at most 30 lines"),
        ("no lines", sale(payment_mode="cash", lines=[]), "add at least one line"),
        ("line missing a pack", sale(payment_mode="cash", lines=[{"item_id": item["id"], "quantity": 1, "pack_size": None}]), "line 1: "),
    ]
    for name, (status, body, _), message in checks:
        assert status == 400 and message in body["error"], (name, status, body)
    assert batch_left(newer["id"]) == 2 and stock_of(item) == 5, "validation failures wrote nothing"

    print("sell entry checks passed")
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
