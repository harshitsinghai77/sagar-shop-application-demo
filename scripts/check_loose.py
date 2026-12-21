"""Throwaway check for M9 loose weight, sell by amount and custom pack weights (SELL-8, SELL-9).
python -m scripts.check_loose

Every record is named "M9 TEST <run>". Cleanup uses the API only: sales and wastage are voided, buys are
deleted (soft), items and vendors are deactivated. Audit records stay, because the Lambda cannot delete them.
Writes to the live tables: run it only after the backend in this branch is deployed.
"""

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta

import scripts.local_server  # noqa: F401  sets the boto3 session and table names
from backend import db, items
from backend.app import lambda_handler

logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
RUN = uuid.uuid4().hex[:6]
NAME = f"M9 TEST {RUN}"
open_sales: list[str] = []
open_wastage: list[str] = []
purchases_made: list[str] = []
items_made: list[tuple[str, dict]] = []  # (id, body for deactivation)
vendors_made: list[tuple[str, str]] = []  # (id, name)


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


def expect_error(status: int, message: str, route: str, **kwargs) -> None:
    got_status, body = call(route, **kwargs)
    assert got_status == status and message in body["error"], (message, got_status, body)


def stock_rows(item_id: str) -> list[dict]:
    status, body = call("GET /api/stock")
    assert status == 200, body
    return [row for row in body["stock"] if row["item_id"] == item_id]


def loose_grams(item_id: str) -> int:
    rows = stock_rows(item_id)
    return rows[0]["grams_left"] if rows else 0


def line_for(pack_size: str, quantity: int, **extra) -> dict:
    return {"pack_size": pack_size, "quantity": quantity, **extra}


try:
    # --- Pure helpers: the rounding and labels the API relies on.
    assert items.money_for("loose", 333, 80000) == 26640
    assert items.money_for("loose", 1, 500) == 1 and items.money_for("loose", 1, 499) == 0, "half up at the paise"
    assert items.money_for("500g", 3, 45000) == 135000
    assert items.quantity_text(3442, "loose") == "3.442 kg" and items.quantity_text(1000, "loose") == "1 kg"
    assert items.quantity_text(1200, "loose") == "1.2 kg" and items.quantity_text(750, "loose") == "750 g"
    assert items.quantity_text(1, "500g") == "1 pack" and items.quantity_text(3, "500g") == "3 packs"
    assert [items.weight_label(g) for g in (750, 1000, 1200, 1250, 2000)] == ["750g", "1kg", "1.2kg", "1.25kg", "2kg"]

    # --- Items. A loose item has a weight price and no pack sizes.
    status, loose = call("POST /api/items", body={
        "name": f"{NAME} Kaju", "category": "Check", "shelf_life_days": 10, "price_paise": 80000, "price_grams": 1000,
    })
    assert status == 201 and loose["price_paise"] == 80000 and loose["price_grams"] == 1000, loose
    assert loose["pack_sizes"] == [], loose
    items_made.append((loose["id"], {"name": loose["name"], "category": "Check", "shelf_life_days": 10,
                                     "price_paise": 80000, "price_grams": 1000}))

    # A packed item with fixed and custom weights. Custom 1000 g is stored as the same label as the fixed 1kg.
    packed_pack_sizes = [
        {"size": "500g", "price_paise": 45000},
        {"weight_g": 1200, "price_paise": 100000},
        {"weight_g": 750, "price_paise": 36000},
        {"weight_g": 1000, "price_paise": 70000},
        {"size": "piece", "price_paise": 5000},
    ]
    status, packed = call("POST /api/items", body={
        "name": f"{NAME} Ladoo", "category": "Check", "shelf_life_days": 10, "pack_sizes": packed_pack_sizes,
    })
    assert status == 201, packed
    assert [p["size"] for p in packed["pack_sizes"]] == ["500g", "750g", "1kg", "1.2kg", "piece"], packed["pack_sizes"]
    assert packed["pack_sizes"][3] == {"size": "1.2kg", "price_paise": 100000, "weight_g": 1200}, packed["pack_sizes"]
    items_made.append((packed["id"], {"name": packed["name"], "category": "Check", "shelf_life_days": 10,
                                      "pack_sizes": [
                                          {"weight_g": p["weight_g"], "price_paise": p["price_paise"]} if "weight_g" in p
                                          else {"size": p["size"], "price_paise": p["price_paise"]}
                                          for p in packed["pack_sizes"]]}))

    status, vendor = call("POST /api/vendors", body={"name": f"{NAME} Vendor"})
    assert status == 201, vendor
    vendors_made.append((vendor["id"], vendor["name"]))

    base_item = {"name": f"{NAME} Bad", "category": "Check", "shelf_life_days": 10}
    expect_error(400, "Add a pack price or a price for any weight.", "POST /api/items", body=base_item)
    expect_error(400, "or the old price_per_kg_paise, not both", "POST /api/items", body={
        **base_item, "price_paise": 1, "price_per_kg_paise": 1, "pack_sizes": [{"size": "250g", "price_paise": 1}]})
    expect_error(400, "send price_paise with price_grams", "POST /api/items", body={
        **base_item, "price_grams": 500, "pack_sizes": [{"size": "250g", "price_paise": 1}]})
    # A packed item may also have a weight price: both are accepted on create.
    status, both = call("POST /api/items", body={**base_item, "name": f"{NAME} Both", "price_paise": 1000, "price_grams": 250,
                                                 "pack_sizes": [{"size": "250g", "price_paise": 1000}]})
    assert status == 201 and both["price_paise"] == 1000 and both["price_grams"] == 250, both
    assert [p["size"] for p in both["pack_sizes"]] == ["250g"], both
    items_made.append((both["id"], {"name": both["name"], "category": "Check", "shelf_life_days": 10,
                                    "price_paise": 1000, "price_grams": 250, "pack_sizes": [{"size": "250g", "price_paise": 1000}]}))
    expect_error(400, "listed twice", "POST /api/items", body={**base_item, "pack_sizes": [
        {"weight_g": 1200, "price_paise": 1}, {"weight_g": 1200, "price_paise": 2}]})
    expect_error(400, "listed twice", "POST /api/items", body={**base_item, "pack_sizes": [
        {"size": "1kg", "price_paise": 1}, {"weight_g": 1000, "price_paise": 2}]})
    expect_error(400, "weight_g must be between 1 and 50000", "POST /api/items", body={**base_item, "pack_sizes": [
        {"weight_g": 60000, "price_paise": 1}]})

    # --- Buy: one loose line in grams at a price per kg, one custom packed line.
    arrived = iso(datetime.now(UTC) - timedelta(hours=1))
    buy = {
        "vendor_id": vendor["id"], "payment_type": "credit", "payment_status": "unpaid", "paid_on": None, "arrived_at": arrived,
        "lines": [
            {"item_id": loose["id"], "pack_size": "loose", "quantity": 5000, "cost_per_kg_paise": 60000},
            {"item_id": packed["id"], "pack_size": "1.2kg", "quantity": 10, "cost_paise": 80000},
            {"item_id": packed["id"], "pack_size": "500g", "quantity": 10, "cost_paise": 30000},
        ],
    }
    status, bought = call("POST /api/purchases", body=buy)
    assert status == 201, bought
    purchases_made.append(bought["id"])
    assert [line["line_total_paise"] for line in bought["lines"]] == [300000, 800000, 300000], bought["lines"]
    loose_batch = next(b for b in bought["batches"] if b["pack_size"] == "loose")
    custom_batch = next(b for b in bought["batches"] if b["pack_size"] == "1.2kg")
    assert loose_batch["quantity"] == loose_batch["quantity_left"] == 5000, loose_batch
    assert loose_batch["cost_per_kg_paise"] == 60000 and "cost_paise" not in loose_batch, loose_batch
    assert custom_batch["quantity_left"] == 10 and custom_batch["cost_paise"] == 80000, custom_batch

    buy_base = {**buy, "lines": []}
    expect_error(400, "is sold by weight, not 500g", "POST /api/purchases", body={**buy_base, "lines": [
        {"item_id": loose["id"], "pack_size": "500g", "quantity": 1, "cost_per_kg_paise": 1}]})
    expect_error(400, "cost_per_kg_paise is required", "POST /api/purchases", body={**buy_base, "lines": [
        {"item_id": loose["id"], "pack_size": "loose", "quantity": 1, "cost_paise": 1}]})
    expect_error(400, "cost_paise is required", "POST /api/purchases", body={**buy_base, "lines": [
        {"item_id": packed["id"], "pack_size": "1.2kg", "quantity": 1, "cost_per_kg_paise": 1}]})
    expect_error(400, "not loose", "POST /api/purchases", body={**buy_base, "lines": [
        {"item_id": packed["id"], "pack_size": "loose", "quantity": 1, "cost_paise": 1}]})
    expect_error(400, "between 1 and 1000000", "POST /api/purchases", body={**buy_base, "lines": [
        {"item_id": loose["id"], "pack_size": "loose", "quantity": 0, "cost_per_kg_paise": 1}]})

    # A loose item with stock cannot switch to packs.
    expect_error(409, "already has stock", "PUT /api/items/{id}", params={"id": loose["id"]}, body={
        "name": loose["name"], "category": "Check", "shelf_life_days": 10, "pack_sizes": [{"size": "250g", "price_paise": 1}],
        "version": loose["version"]})

    # --- Sales by weight (SELL-8).
    status, by_weight = call("POST /api/sales", body={"payment_mode": "cash", "lines": [
        {"item_id": loose["id"], **line_for("loose", 333)}]})
    assert status == 201, by_weight
    open_sales.append(by_weight["id"])
    line = by_weight["lines"][0]
    assert line["pack_size"] == "loose" and line["quantity"] == 333 and line["line_total_paise"] == 26640, line
    assert line["standard_price_paise"] == 80000 and line["charged_price_paise"] == 80000, line
    assert line["allocations"] == [{"batch_id": loose_batch["id"], "quantity": 333}], line
    assert by_weight["total_paise"] == 26640 and by_weight["discount_paise"] == 0, by_weight

    # --- Sale by amount (SELL-9): Rs 100 at Rs 800/kg is 125 g.
    status, by_amount = call("POST /api/sales", body={"payment_mode": "upi", "lines": [
        {"item_id": loose["id"], "pack_size": "loose", "amount_paise": 10000}]})
    assert status == 201, by_amount
    open_sales.append(by_amount["id"])
    assert by_amount["lines"][0]["quantity"] == 125 and by_amount["lines"][0]["line_total_paise"] == 10000, by_amount

    # --- Charged price per kg and a discount: 1000 g at Rs 700/kg, and Rs 70 worth at Rs 700/kg (100 g).
    status, discounted = call("POST /api/sales", body={"payment_mode": "cash", "lines": [
        {"item_id": loose["id"], "pack_size": "loose", "quantity": 1000, "charged_price_paise": 70000},
        {"item_id": loose["id"], "pack_size": "loose", "amount_paise": 7000, "charged_price_paise": 70000},
    ]})
    assert status == 201, discounted
    open_sales.append(discounted["id"])
    first, second = discounted["lines"]
    assert first["line_total_paise"] == 70000 and second["quantity"] == 100 and second["line_total_paise"] == 7000, discounted
    assert discounted["discount_paise"] == 11000 and discounted["total_paise"] == 77000, discounted

    # --- A packed custom-weight sale still works, priced per pack.
    status, packs = call("POST /api/sales", body={"payment_mode": "cash", "lines": [
        {"item_id": packed["id"], "pack_size": "1.2kg", "quantity": 2}]})
    assert status == 201 and packs["total_paise"] == 200000 and packs["lines"][0]["quantity"] == 2, packs
    open_sales.append(packs["id"])

    # --- Sale validation: nothing is written on failure.
    sale_base = {"payment_mode": "cash"}
    expect_error(400, "not both or neither", "POST /api/sales", body={**sale_base, "lines": [
        {"item_id": loose["id"], "pack_size": "loose", "quantity": 1, "amount_paise": 100}]})
    expect_error(400, "not both or neither", "POST /api/sales", body={**sale_base, "lines": [
        {"item_id": loose["id"], "pack_size": "loose"}]})
    expect_error(400, "only items sold loose can be sold by amount", "POST /api/sales", body={**sale_base, "lines": [
        {"item_id": packed["id"], "pack_size": "1.2kg", "amount_paise": 100}]})
    expect_error(400, "buys less than 1 g", "POST /api/sales", body={**sale_base, "lines": [
        {"item_id": loose["id"], "pack_size": "loose", "amount_paise": 1}]})
    expect_error(400, "not loose", "POST /api/sales", body={**sale_base, "lines": [
        {"item_id": packed["id"], "pack_size": "loose", "quantity": 1}]})
    expect_error(400, "between 1 and 50000", "POST /api/sales", body={**sale_base, "lines": [
        {"item_id": loose["id"], "pack_size": "loose", "quantity": 50001}]})
    assert loose_grams(loose["id"]) == 3442, "validation failures wrote nothing"

    # --- Oversell: readable message in grams, and the packed message for the custom pack.
    status, short = call("POST /api/sales", body={**sale_base, "lines": [
        {"item_id": loose["id"], "pack_size": "loose", "quantity": 3443}]})
    assert status == 409 and f"Only 3.442 kg of {loose['name']} left." in short["error"], short
    assert short["stock"] == {"item_id": loose["id"], "pack_size": "loose", "grams_left": 3442}, short
    status, short_packs = call("POST /api/sales", body={**sale_base, "lines": [
        {"item_id": packed["id"], "pack_size": "1.2kg", "quantity": 9}]})
    assert status == 409 and f"Only 8 packs of {packed['name']} 1.2kg left." in short_packs["error"], short_packs
    assert short_packs["stock"] == {"item_id": packed["id"], "pack_size": "1.2kg", "packs_left": 8}, short_packs

    # --- Stock: loose in grams with unit g. Packed rows keep their shape (no unit field).
    assert stock_rows(loose["id"]) == [{"item_id": loose["id"], "pack_size": "loose", "unit": "g", "grams_left": 3442, "expired_grams": 0}]
    assert [r for r in stock_rows(packed["id"]) if r["pack_size"] == "1.2kg"] == [
        {"item_id": packed["id"], "pack_size": "1.2kg", "packs_left": 8, "expired_packs": 0}]
    assert loose["id"] not in call("GET /api/stock")[1]["low"], "loose stock above zero is not low"

    # --- Wastage in grams (WASTE-1) and a grams stock count (STOCK-3).
    status, waste = call("POST /api/wastage", body={"batch_id": loose_batch["id"], "quantity": 100, "reason": "spoiled"})
    assert status == 201 and waste["pack_size"] == "loose" and waste["quantity"] == 100, waste
    assert waste["cost_per_kg_paise"] == 60000 and "cost_paise" not in waste and waste["loss_paise"] == 6000, waste
    open_wastage.append(waste["id"])
    expect_error(409, "Only 3.342 kg left in this batch.", "POST /api/wastage", body={
        "batch_id": loose_batch["id"], "quantity": 3343, "reason": "spoiled"})
    status, count = call("POST /api/wastage", body={"batch_id": loose_batch["id"], "reason": "count_difference", "counted": 3000})
    assert status == 201 and count["quantity"] == 342 and count["loss_paise"] == 20520, count
    open_wastage.append(count["id"])
    assert loose_grams(loose["id"]) == 3000

    # --- Void gives the grams back to the batch (AUD-2).
    status, voided = call("DELETE /api/sales/{id}", params={"id": by_weight["id"]}, query={"version": "1"})
    assert status == 200 and voided["deleted"] is True, voided
    open_sales.remove(by_weight["id"])
    assert loose_grams(loose["id"]) == 3333, "the 333 g came back"

    # --- Reports: grams and packs kept apart, money unchanged. Today in IST.
    today = db.ist_date(db.now_iso())
    status, report = call("GET /api/reports", query={"from": today, "to": today})
    assert status == 200, report
    row = next(r for r in report["items"] if r["item_id"] == loose["id"])
    assert row["unit"] == "g" and row["grams_sold"] == 1225 and row["packs_sold"] == 0, row
    assert row["sales_paise"] == 87000 and row["cogs_paise"] == 73500, row
    assert row["wastage_grams"] == 442 and row["wastage_packs"] == 0 and row["wastage_paise"] == 26520, row
    assert row["profit_paise"] == 87000 - 73500 - 26520 and row["discount_paise"] == 11000, row
    packed_row = next(r for r in report["items"] if r["item_id"] == packed["id"])
    assert packed_row["unit"] == "pack" and packed_row["packs_sold"] == 2 and packed_row["grams_sold"] == 0, packed_row
    vendor_row = next(v for v in report["vendors"] if v["vendor_id"] == vendor["id"])
    assert vendor_row["grams_bought"] == 5000 and vendor_row["packs_bought"] == 20, vendor_row
    assert vendor_row["wastage_grams"] == 442 and vendor_row["wastage_grams_pct"] == 8.8, vendor_row
    status, staff_report = call("GET /api/reports", role="staff", query={"from": today, "to": today})
    assert status == 403, staff_report

    # --- Batch filter for loose stock (the buy page and the sale UI use it).
    status, batches = call("GET /api/batches", query={"item_id": loose["id"], "pack_size": "loose"})
    assert status == 200 and batches["batches"] and all(b["pack_size"] == "loose" for b in batches["batches"]), batches
    assert call("GET /api/batches", query={"pack_size": "1.2kg"})[0] == 200

    print("loose weight, sell by amount and custom pack checks passed")
finally:
    failures: list[str] = []

    def attempt(label: str, route: str, **kwargs) -> None:
        try:
            status, body = call(route, **kwargs)
            if status >= 300:
                failures.append(f"{label}: {status} {body}")
        except Exception as error:  # keep cleaning the rest even if one step fails
            failures.append(f"{label}: {error}")

    for sale_id in open_sales:
        attempt(f"void sale {sale_id}", "DELETE /api/sales/{id}", params={"id": sale_id}, query={"version": "1"})
    for entry_id in open_wastage:
        attempt(f"void wastage {entry_id}", "DELETE /api/wastage/{id}", params={"id": entry_id}, query={"version": "1"})
    for purchase_id in purchases_made:
        attempt(f"delete buy {purchase_id}", "DELETE /api/purchases/{id}", params={"id": purchase_id}, query={"version": "1"})
    for item_id, body in items_made:
        attempt(f"deactivate item {item_id}", "PUT /api/items/{id}", params={"id": item_id}, body={**body, "active": False, "version": 1})
    for vendor_id, name in vendors_made:
        attempt(f"deactivate vendor {vendor_id}", "PUT /api/vendors/{id}", params={"id": vendor_id},
                body={"name": name, "is_main": False, "active": False, "version": 1})
    print(f"cleanup done; failures: {failures or 'none'}")
    if failures:
        raise SystemExit("cleanup incomplete, see the list above")
