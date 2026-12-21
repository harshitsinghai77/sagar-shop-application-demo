"""Throwaway check for SELL-8: an item sells by weight when it has a weight price. No sold_loose toggle.
python -m scripts.check_any_weight

Writes nothing to DynamoDB. Pure helpers and validation are asserted directly. Create, update and stock
run through the real handlers with db reads and writes replaced by in-memory fakes.
"""

import json
from typing import Any
from unittest import mock

import scripts.local_server  # noqa: F401  sets the boto3 session and table names
from backend import db, expiry, items, purchases, sales
from backend.app import lambda_handler
from backend.web import ApiError

OWNER = {"requestContext": {"authorizer": {"jwt": {"claims": {"username": "check-owner", "cognito:groups": "[owner]"}}}}}
PACK_INPUT = {"size": "250g", "price_paise": 20000}
BASE = {"name": "Kaju", "category": "Check", "shelf_life_days": 10}
PACKED = {"id": "p", "name": "Ladoo", "pack_sizes": [{"size": "250g", "price_paise": 20000, "weight_g": 250}]}
WEIGHT_ONLY = {"id": "w", "name": "Badam", "pack_sizes": [], "price_paise": 80000, "price_grams": 1000}
BOTH = {**PACKED, "id": "b", "price_paise": 100000, "price_grams": 750}
LEGACY_LOOSE = {"id": "l", "name": "Jaggery", "sold_loose": True, "price_per_kg_paise": 50000}  # saved before SELL-8, no pack_sizes key


def call(route: str, body: dict[str, Any] | None = None, path: dict[str, str] | None = None) -> tuple[int, dict[str, Any]]:
    event = {**OWNER, "routeKey": route, "pathParameters": path, "body": json.dumps(body) if body is not None else None}
    result = lambda_handler(event, None)
    return result["statusCode"], json.loads(result["body"])


def raises(message: str, fn: Any, *args: Any) -> None:
    try:
        fn(*args)
    except ApiError as error:
        assert message in error.message, (message, error.message)
        return
    raise AssertionError(f"expected 400 with {message!r}")


# pack_options and sold_as: packs, weight, both, and legacy items.
assert items.pack_options(PACKED) == ["250g"]
assert items.pack_options(WEIGHT_ONLY) == ["loose"]
assert items.pack_options(BOTH) == ["250g", "loose"]
assert items.pack_options(LEGACY_LOOSE) == ["loose"], "old sold_loose item with a price per kg still sells by weight"
assert items.pack_options({"id": "x", "sold_loose": True, "pack_sizes": [{"size": "250g", "price_paise": 1}]}) == ["250g"], "sold_loose is ignored"
assert items.sold_as(PACKED) == "in 250g" and items.sold_as(WEIGHT_ONLY) == "by weight"
assert items.sold_as(BOTH) == "in 250g or by weight"
assert items.loose_price(WEIGHT_ONLY) == (80000, 1000) and items.loose_price(PACKED) is None

# Price maths for a weight price: grams from an amount, amount from grams, and the discount (SELL-8, SELL-9, PL-3).
LOOSE_750 = {"id": "x1", "name": "Kaju", "price_paise": 100000, "price_grams": 750}
LEGACY_KG = {"id": "x2", "name": "Badam", "price_per_kg_paise": 80000}
assert items.loose_price(LOOSE_750) == (100000, 750)
assert items.money_for("loose", 750, 100000, 750) == 100000, "750 g at Rs 1000 per 750 g"
assert items.money_for("loose", 1, 100000, 750) == 133, "1 g at Rs 1000 per 750 g is 133.33 paise, half up to 133"
assert items.money_for("loose", 1, 500) == 1 and items.money_for("loose", 1, 499) == 0, "default 1000 g, half up"
assert items.money_for("loose", 333, 80000) == 26640, "legacy Rs 800 per kg, 333 g"
assert items.money_for("500g", 3, 45000) == 135000, "packs are not rounded"
line = sales._loose_line(LOOSE_750, {"item_id": "x1", "pack_size": "loose", "amount_paise": 10000}, 1)
assert (line["quantity"], line["line_total_paise"]) == (75, 10000), "Rs 100 at Rs 1000 per 750 g is 75 g"
line = sales._loose_line(LEGACY_KG, {"item_id": "x2", "pack_size": "loose", "amount_paise": 10000}, 1)
assert line["quantity"] == 125, "Rs 100 at Rs 800 per kg is 125 g"
raises("that amount buys less than 1 g", sales._loose_line, LOOSE_750, {"item_id": "x1", "pack_size": "loose", "amount_paise": 1}, 1)
raises("a free loose item", sales._loose_line, {**LOOSE_750, "price_paise": 0}, {"item_id": "x1", "pack_size": "loose", "amount_paise": 100}, 1)
line = sales._loose_line(LEGACY_KG, {"item_id": "x2", "pack_size": "loose", "quantity": 333}, 1)
assert line["line_total_paise"] == 26640 and line["price_grams"] == 1000, line
line = sales._loose_line(LOOSE_750, {"item_id": "x1", "pack_size": "loose", "quantity": 375, "charged_price_paise": 90000}, 1)
assert line["line_total_paise"] == 45000 and line["standard_price_paise"] == 100000, "375 g at Rs 900 per 750 g"
assert sales.line_discount_paise(line) == 5000, "Rs 100 off per 750 g, for 375 g"
half = {"pack_size": "loose", "quantity": 1, "standard_price_paise": 100000, "charged_price_paise": 99625, "price_grams": 750}
assert sales.line_discount_paise(half) == 1, "375 paise per 750 g for 1 g is 0.5, half up to 1"
legacy_line = {"pack_size": "loose", "quantity": 500, "standard_price_paise": 80000, "charged_price_paise": 70000}
assert sales.line_discount_paise(legacy_line) == 5000, "lines saved before price_grams count per 1000 g"
packed = {"pack_size": "500g", "quantity": 3, "standard_price_paise": 45000, "charged_price_paise": 40000}
assert sales.line_discount_paise(packed) == 15000, "pack lines unchanged"

# Validation of the item body: both, weight only, packs only, neither, and the legacy alias.
both_fields = items._fields({**BASE, "pack_sizes": [PACK_INPUT], "price_paise": 100000, "price_grams": 750})
assert both_fields["pack_sizes"][0]["size"] == "250g" and both_fields["price_grams"] == 750
weight_fields = items._fields({**BASE, "pack_sizes": [], "sold_loose": False, "price_paise": 80000})
assert weight_fields["pack_sizes"] == [] and weight_fields["price_grams"] == 1000 and "sold_loose" not in weight_fields
assert "price_paise" not in items._fields({**BASE, "pack_sizes": [PACK_INPUT]}), "packs only: no weight price stored"
alias_fields = items._fields({**BASE, "pack_sizes": [], "price_per_kg_paise": 80000})
assert (alias_fields["price_paise"], alias_fields["price_grams"]) == (80000, 1000) and "price_per_kg_paise" not in alias_fields
raises("Add a pack price or a price for any weight.", items._fields, {**BASE, "pack_sizes": []})
raises("Add a pack price or a price for any weight.", items._fields, {**BASE, "sold_loose": True})
raises("not both", items._fields, {**BASE, "pack_sizes": [], "price_paise": 1, "price_per_kg_paise": 1})
raises("price_paise with price_grams", items._fields, {**BASE, "pack_sizes": [PACK_INPUT], "price_grams": 750})

# Requests that fail validation: no database call is reached.
status, got = call("POST /api/items", {**BASE, "pack_sizes": []})
assert status == 400 and got["error"] == "Add a pack price or a price for any weight.", got
status, got = call("POST /api/items", {**BASE, "pack_sizes": [], "price_paise": 1, "price_per_kg_paise": 1})
assert status == 400 and "not both" in got["error"], got

# Create a weight-only item with the real handler. Reads return nothing and the write is captured, not sent.
with (
    mock.patch.object(db, "scan_all", return_value=[]),
    mock.patch.object(db, "new_id", return_value="new1"),
    mock.patch.object(db, "save_with_audit", side_effect=lambda **kw: kw["item"]) as save,
):
    status, got = call("POST /api/items", {**BASE, "sold_loose": True, "price_paise": 80000})
    assert status == 201, got
    stored = save.call_args.kwargs["item"]
    assert stored["price_paise"] == 80000 and stored["pack_sizes"] == [] and "sold_loose" not in stored, stored

# Edit a packed item that had a weight price: the removed weight price and sold_loose are dropped from the saved record.
old = {**BOTH, "version": 1, "active": True, "sold_loose": True, "name": "Ladoo"}
with (
    mock.patch.object(db, "get_item", return_value=old),
    mock.patch.object(db, "save_with_audit", side_effect=lambda **kw: kw["item"]) as save,
):
    status, got = call("PUT /api/items/{id}", {**BASE, "name": "Ladoo", "version": 1, "pack_sizes": [PACK_INPUT]}, {"id": "b"})
    assert status == 200, got
    saved = save.call_args.kwargs["item"]
    assert "price_paise" not in saved and "price_grams" not in saved and "sold_loose" not in saved, saved
    assert [pack["size"] for pack in saved["pack_sizes"]] == ["250g"]

# The list output: a weight price shows as price_paise and price_grams, and sold_loose is derived from it.
assert items._listed(BOTH)["sold_loose"] is True and items._listed(PACKED)["sold_loose"] is False
assert items._listed(LEGACY_LOOSE)["price_per_kg_paise"] == 50000

# SELL-8: rows saved with no pack_sizes key come back with pack_sizes == [] from the list shape and the merge response.
no_key = {"id": "n", "name": "Badam", "active": True, "price_paise": 80000, "price_grams": 1000, "version": 1}
assert items._listed(no_key)["pack_sizes"] == []
assert items._listed(PACKED)["pack_sizes"] == PACKED["pack_sizes"]
target = {"id": "t", "name": "Kaju Katli", "active": True, "version": 3}
with (
    mock.patch.object(db, "get_item", side_effect=lambda kind, item_id: {"n": no_key, "t": target}[item_id]),
    mock.patch.object(db, "save_with_audit", side_effect=lambda **kw: kw["item"]),
):
    status, got = call("POST /api/items/{id}/merge", {"into": "t", "version": 1}, {"id": "n"})
assert status == 200 and got["pack_sizes"] == [] and got["active"] is False, got

# Stock: low alerts count packs only, and an item is out only with no sellable packs and no sellable grams.
day = expiry.today()
future, past = "2999-01-01", "2000-01-01"
batches = [
    {"item_id": "p", "pack_size": "250g", "quantity_left": 4, "expiry_date": future},
    {"item_id": "w", "pack_size": "loose", "quantity_left": 500, "expiry_date": future},
    {"item_id": "q", "pack_size": "250g", "quantity_left": 2, "expiry_date": past},
]
catalogue = [
    {"id": "p", "name": "Ladoo", "active": True, "low_stock_threshold": 5},  # 4 packs, at or under 5: low
    {"id": "w", "name": "Badam", "active": True, "low_stock_threshold": 5},  # grams only: not low, not out
    {"id": "q", "name": "Jalebi", "active": True, "low_stock_threshold": 3},  # expired only: out
    {"id": "z", "name": "Chikki", "active": True, "low_stock_threshold": 0},  # no stock: out
    {"id": "m", "name": "Merged", "active": False, "low_stock_threshold": 0},  # inactive: never listed
]


def fake_scan(kind: str, fields: Any = None, condition: Any = None) -> list[dict[str, Any]]:
    return batches if kind == purchases.BATCH else catalogue


with mock.patch.object(db, "scan_all", side_effect=fake_scan):
    status, got = call("GET /api/stock")
assert status == 200, got
assert got["low"] == ["p", "q", "z"], got["low"]
assert {"item_id": "w", "pack_size": "loose", "unit": "g", "grams_left": 500, "expired_grams": 0} in got["stock"], got["stock"]

print("check_any_weight: all assertions passed")
