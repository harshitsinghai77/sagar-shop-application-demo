"""Throwaway check for the loose price as an amount for a weight (SELL-8, SELL-9).
python -m scripts.check_loose_price

Writes nothing to DynamoDB. Pure helpers are asserted directly, and only requests that fail validation before any write
go through lambda_handler.
"""

import json
import logging

import scripts.local_server  # noqa: F401  sets the boto3 session and table names
from backend import items, sales
from backend.app import lambda_handler
from backend.web import ApiError

logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

LOOSE_750 = {"id": "x1", "name": "Kaju", "sold_loose": True, "price_paise": 100000, "price_grams": 750}
LEGACY_KG = {"id": "x2", "name": "Badam", "sold_loose": True, "price_per_kg_paise": 80000}


def call(route: str, body: dict) -> tuple[int, dict]:
    event = {
        "routeKey": route,
        "pathParameters": None,
        "queryStringParameters": None,
        "body": json.dumps(body),
        "requestContext": {"authorizer": {"jwt": {"claims": {"username": "check-owner", "cognito:groups": "[owner]"}}}},
    }
    result = lambda_handler(event, None)
    return result["statusCode"], json.loads(result["body"])


def expect_400(message: str, route: str, body: dict) -> None:
    status, got = call(route, body)
    assert status == 400 and message in got["error"], (message, status, got)


def line_error(item: dict, entry: dict) -> str:
    try:
        sales._loose_line(item, entry, 1)
    except ApiError as error:
        return error.message
    raise AssertionError(f"expected an error for {entry}")


# --- Pure helpers: the arithmetic the API relies on.
assert items.loose_price(LOOSE_750) == (100000, 750)
assert items.loose_price(LEGACY_KG) == (80000, 1000), "old items read as price per 1000 g"
assert items.money_for("loose", 750, 100000, 750) == 100000, "750 g at Rs 1000 per 750 g"
assert items.money_for("loose", 1, 100000, 750) == 133, "1 g at Rs 1000 per 750 g is 133.33 paise, half up gives 133"
assert items.money_for("loose", 1, 500) == 1 and items.money_for("loose", 1, 499) == 0, "1000 g default keeps half up"
assert items.money_for("loose", 333, 80000) == 26640, "legacy Rs 800 per kg, 333 g"
assert items.money_for("500g", 3, 45000) == 135000, "packs are not rounded"

# SELL-9 by amount: Rs 100 at Rs 1000 per 750 g is 75 g; Rs 100 at Rs 800 per kg is 125 g.
line = sales._loose_line(LOOSE_750, {"item_id": "x1", "pack_size": "loose", "amount_paise": 10000}, 1)
assert (line["quantity"], line["line_total_paise"], line["price_grams"]) == (75, 10000, 750), line
assert line["standard_price_paise"] == 100000 and line["charged_price_paise"] == 100000, line
line = sales._loose_line(LEGACY_KG, {"item_id": "x2", "pack_size": "loose", "amount_paise": 10000}, 1)
assert (line["quantity"], line["price_grams"]) == (125, 1000), line

# SELL-8 by weight: 333 g of legacy Rs 800/kg is 26640 paise; a charged override is per price_grams.
line = sales._loose_line(LEGACY_KG, {"item_id": "x2", "pack_size": "loose", "quantity": 333}, 1)
assert line["line_total_paise"] == 26640 and line["price_grams"] == 1000, line
line = sales._loose_line(LOOSE_750, {"item_id": "x1", "pack_size": "loose", "quantity": 375, "charged_price_paise": 90000}, 1)
assert line["line_total_paise"] == 45000, line  # 375 g at Rs 900 per 750 g
assert line["standard_price_paise"] == 100000 and line["charged_price_paise"] == 90000, line

# PL-3 discount: standard minus charged, times grams over price_grams, half up.
assert sales.line_discount_paise(line) == 5000, "Rs 100 off per 750 g, for 375 g"
half = {"pack_size": "loose", "quantity": 1, "standard_price_paise": 100000, "charged_price_paise": 99625, "price_grams": 750}
assert sales.line_discount_paise(half) == 1, "375 paise per 750 g for 1 g is 0.5, half up to 1"
legacy_line = {"pack_size": "loose", "quantity": 500, "standard_price_paise": 80000, "charged_price_paise": 70000}
assert sales.line_discount_paise(legacy_line) == 5000, "lines saved before price_grams count per 1000 g"
packed = {"pack_size": "500g", "quantity": 3, "standard_price_paise": 45000, "charged_price_paise": 40000}
assert sales.line_discount_paise(packed) == 15000, "pack lines unchanged"

# The list shows a loose price as price_paise and price_grams. price_per_kg_paise is only added for 1000 g prices.
assert items._listed({**LOOSE_750, "price_per_kg_paise": 1}) == {**LOOSE_750}, "stale per-kg field dropped"
assert items._listed(LEGACY_KG)["price_per_kg_paise"] == 80000 and items._listed(LEGACY_KG)["price_grams"] == 1000

# Validation of the item form (pure, no write).
owner_body = {"name": "Kaju", "category": "Check", "shelf_life_days": 10, "sold_loose": True}
assert items._fields({**owner_body, "price_paise": 100000, "price_grams": 750})["price_grams"] == 750
assert items._fields({**owner_body, "price_per_kg_paise": 80000})["price_grams"] == 1000
assert items._fields({**owner_body, "price_per_kg_paise": 80000}).get("price_per_kg_paise") is None, "new items store price_paise only"
assert items._fields({**owner_body, "price_paise": 100000})["price_grams"] == 1000, "price_grams defaults to 1000"

# --- Requests that fail validation before any write, through the Lambda handler.
item_route = "POST /api/items"
expect_400("not both", item_route, {**owner_body, "price_paise": 100000, "price_per_kg_paise": 80000})
expect_400("not both", item_route, {**owner_body, "price_per_kg_paise": 80000, "price_grams": 750})
expect_400("price_grams must be between 1 and 50000", item_route, {**owner_body, "price_paise": 100000, "price_grams": 0})
expect_400("price_grams must be between 1 and 50000", item_route, {**owner_body, "price_paise": 100000, "price_grams": 50001})
expect_400("price_paise is required", item_route, {**owner_body, "price_grams": 750})
expect_400("only for items sold loose", item_route, {**owner_body, "sold_loose": False, "price_grams": 750, "pack_sizes": []})
expect_400("only for items sold loose", item_route, {**owner_body, "sold_loose": False, "price_per_kg_paise": 80000, "pack_sizes": []})

# Sale line checks that fail before any write: both fields, neither field, free item by amount.
assert line_error(LOOSE_750, {"item_id": "x1", "pack_size": "loose", "quantity": 1, "amount_paise": 1}).startswith("send either")
assert line_error(LOOSE_750, {"item_id": "x1", "pack_size": "loose"}).startswith("send either")
assert line_error({**LOOSE_750, "price_paise": 0}, {"item_id": "x1", "pack_size": "loose", "amount_paise": 100}).startswith("a free")
assert line_error(LOOSE_750, {"item_id": "x1", "pack_size": "loose", "amount_paise": 1}).startswith("that amount buys less")

print("check_loose_price: all assertions passed")
