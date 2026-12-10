"""Throwaway check for the M4 wastage, stock count and low stock API against the real tables.
python -m scripts.check_wastage   (cleans up every item, vendor, buy, batch, wastage entry and audit record it creates)
"""

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta

import scripts.local_server  # noqa: F401  sets the boto3 profile session and table names
from backend import db
from backend.app import lambda_handler

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
RUN = uuid.uuid4().hex[:6]
made: list[tuple[str, str]] = []  # (entity type, id) for items, vendors, buys and wastage entries
batch_ids: list[str] = []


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
    result = lambda_handler(event, None)
    return result["statusCode"], json.loads(result["body"])


def make(route: str, body: dict) -> dict:
    status, saved = call(route, body=body)
    assert status == 201, saved
    made.append(("ITEM" if "items" in route else "VENDOR", saved["id"]))
    return saved


def batch_left(batch_id: str) -> int:
    return int(db.table("BATCH").get_item(Key={"id": batch_id}, ConsistentRead=True)["Item"]["quantity_left"])


def stock() -> dict:
    status, body = call("GET /api/stock")
    assert status == 200, body
    return body


try:
    # Setup: item with low stock threshold 5, vendor, one buy of 10 packs at Rs 300.
    item = make("POST /api/items", {
        "name": f"Check Wastage {RUN}", "category": "Check", "shelf_life_days": 10, "low_stock_threshold": 5,
        "pack_sizes": [{"size": "500g", "price_paise": 45000}],
    })
    vendor = make("POST /api/vendors", {"name": f"Check Wastage Vendor {RUN}"})
    status, bought = call("POST /api/purchases", body={
        "vendor_id": vendor["id"], "payment_type": "credit", "payment_status": "unpaid", "paid_on": None,
        "arrived_at": iso(datetime.now(UTC) - timedelta(hours=1)),
        "lines": [{"item_id": item["id"], "pack_size": "500g", "quantity": 10, "cost_paise": 30000}],
    })
    assert status == 201, bought
    made.append(("PURCHASE", bought["id"]))
    batch = bought["batches"][0]
    batch_ids.append(batch["id"])
    assert item["id"] not in stock()["low"], "10 packs is above the threshold"

    # 1. Owner records 2 spoiled packs and sees the cost and the loss.
    status, owner_waste = call("POST /api/wastage", body={"batch_id": batch["id"], "quantity": 2, "reason": "spoiled", "note": "soft"})
    assert status == 201 and owner_waste["cost_paise"] == 30000 and owner_waste["loss_paise"] == 60000, owner_waste
    assert owner_waste["quantity"] == 2 and owner_waste["deleted"] is False and owner_waste["version"] == 1, owner_waste
    made.append(("WASTE", owner_waste["id"]))
    assert batch_left(batch["id"]) == 8

    # 2. Staff records 1 damaged pack and gets no cost or loss fields back.
    status, staff_waste = call("POST /api/wastage", role="staff", body={"batch_id": batch["id"], "quantity": 1, "reason": "damaged"})
    assert status == 201, staff_waste
    assert "cost_paise" not in staff_waste and "loss_paise" not in staff_waste, staff_waste
    made.append(("WASTE", staff_waste["id"]))
    assert batch_left(batch["id"]) == 7 and item["id"] not in stock()["low"], "7 is above the threshold of 5"

    # 3. Stock count: staff gets 403, a higher count is refused, a matching count is refused, a lower count records the difference.
    status, body = call("POST /api/wastage", role="staff", body={"batch_id": batch["id"], "reason": "count_difference", "counted": 3})
    assert status == 403 and body["error"] == "owner only", body
    status, body = call("POST /api/wastage", body={"batch_id": batch["id"], "reason": "count_difference", "counted": 8})
    assert status == 400 and body["error"] == "The count is higher than the stock. Enter a buy to add stock.", body
    status, body = call("POST /api/wastage", body={"batch_id": batch["id"], "reason": "count_difference", "counted": 7})
    assert status == 400 and body["error"] == "The count matches the stock. Nothing to record.", body
    status, count = call("POST /api/wastage", body={"batch_id": batch["id"], "reason": "count_difference", "counted": 4})
    assert status == 201 and count["quantity"] == 3 and count["reason"] == "count_difference", count
    assert count["loss_paise"] == 90000, count
    made.append(("WASTE", count["id"]))
    assert batch_left(batch["id"]) == 4
    assert item["id"] in stock()["low"], "4 is at or below the threshold of 5"
    rows = [r for r in stock()["stock"] if r["item_id"] == item["id"]]
    assert rows == [{"item_id": item["id"], "pack_size": "500g", "packs_left": 4, "expired_packs": 0}], rows

    # 4. The list: owner sees loss and staff sees no loss anywhere in the response.
    status, owner_list = call("GET /api/wastage")
    assert status == 200, owner_list
    live = [r for r in owner_list["wastage"] if not r["deleted"]]
    totals = owner_list["totals"]
    assert totals["count"] == len(live) and totals["packs"] == sum(int(r["quantity"]) for r in live), totals
    assert totals["by_reason"]["spoiled"] >= 2 and totals["by_reason"]["count_difference"] >= 3, totals
    assert totals["loss_paise"] == sum(int(r["loss_paise"]) for r in live), totals
    status, staff_list = call("GET /api/wastage", role="staff")
    assert status == 200 and "loss_paise" not in staff_list["totals"], staff_list["totals"]
    assert "cost_paise" not in json.dumps(staff_list) and "loss_paise" not in json.dumps(staff_list)
    assert {owner_waste["id"], staff_waste["id"], count["id"]} <= {r["id"] for r in staff_list["wastage"]}

    # 5. History: staff see no cost in the wastage audit, the owner does.
    status, staff_hist = call("GET /api/history/{kind}/{id}", role="staff", params={"kind": "waste", "id": count["id"]})
    assert status == 200 and [h["action"] for h in staff_hist["history"]] == ["create"], staff_hist
    assert "cost_paise" not in json.dumps(staff_hist) and "loss_paise" not in json.dumps(staff_hist)
    status, owner_hist = call("GET /api/history/{kind}/{id}", params={"kind": "waste", "id": count["id"]})
    assert "cost_paise" in json.dumps(owner_hist)

    # 6. Void: staff get 403, the owner voids the count and its 3 packs come back. A second void is refused.
    status, body = call("DELETE /api/wastage/{id}", role="staff", params={"id": count["id"]}, query={"version": "1"})
    assert status == 403, body
    status, voided = call("DELETE /api/wastage/{id}", params={"id": count["id"]}, query={"version": "1"})
    assert status == 200 and voided["deleted"] is True and voided["version"] == 2, voided
    assert batch_left(batch["id"]) == 7 and item["id"] not in stock()["low"], "the packs are back"
    status, body = call("DELETE /api/wastage/{id}", params={"id": count["id"]}, query={"version": "2"})
    assert status == 409 and body["error"] == "This wastage entry was already voided.", body
    status, one = call("GET /api/wastage/{id}", role="staff", params={"id": count["id"]})
    assert status == 200 and one["deleted"] is True and "loss_paise" not in one, one

    # 7. Validation: refused entries write nothing.
    left_before = batch_left(batch["id"])
    checks = [
        ("more than left", {"batch_id": batch["id"], "quantity": 8, "reason": "spoiled"}, 409, "Only 7 packs left in this batch."),
        ("zero packs", {"batch_id": batch["id"], "quantity": 0, "reason": "spoiled"}, 400, "quantity must be between 1 and"),
        ("no reason", {"batch_id": batch["id"], "quantity": 1}, 400, "reason must be one of"),
        ("too old", {"batch_id": batch["id"], "quantity": 1, "reason": "other", "wasted_at": iso(datetime.now(UTC) - timedelta(days=8))}, 400, "can't be more than 7 days in the past"),
        ("unknown batch", {"batch_id": uuid.uuid4().hex, "quantity": 1, "reason": "other"}, 400, "batch not found"),
    ]
    for name, payload, expected, message in checks:
        status, body = call("POST /api/wastage", body=payload)
        assert status == expected and message in body["error"], (name, status, body)
    assert batch_left(batch["id"]) == left_before == 7, "refused entries wrote nothing"

    # 8. Out of stock: the last 7 packs are wasted, so the item has no stock row and is still listed as low.
    status, last = call("POST /api/wastage", body={"batch_id": batch["id"], "quantity": 7, "reason": "expired"})
    assert status == 201, last
    made.append(("WASTE", last["id"]))
    assert batch_left(batch["id"]) == 0 and item["id"] in stock()["low"], "out of stock is always listed"
    assert all(r["item_id"] != item["id"] for r in stock()["stock"]), "no stock row at zero"

    print("wastage checks passed")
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
    for batch_id in batch_ids:
        attempt(f"batch {batch_id}", lambda b=batch_id: db.table("BATCH").delete_item(Key={"id": b}))
    print(f"cleaned up {len(made)} entries and {len(batch_ids)} batches; cleanup failures: {failures or 'none'}")
    if failures:
        raise SystemExit("cleanup incomplete, see the list above")
