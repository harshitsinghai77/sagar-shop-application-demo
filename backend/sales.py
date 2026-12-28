"""Sell entries, voids and stock per item and pack size (SELL-1 to SELL-9, AUD-1, AUD-2). Spec: docs/m3-sell-entry.md, docs/m9-client-feedback.md."""

from collections import Counter
from datetime import timedelta
from http import HTTPStatus
from typing import Any

from boto3.dynamodb.conditions import Attr

from backend import db, expiry, items, purchases, validate
from backend.web import (
    ApiError,
    Event,
    Response,
    User,
    current_user,
    json_body,
    json_response,
    path_param,
    require_owner,
)

ENTITY = "SALE"
PAYMENT_MODES = ("cash", "upi", "card")
MAX_LINES = 30  # DynamoDB allows 100 items per transaction: 3 audit and sale writes plus up to 90 batch updates.
MAX_BATCHES = 90
MAX_QUANTITY = 1_000  # packs per packed line
MAX_LOOSE_GRAMS = 50_000  # grams per loose line (50 kg)
MAX_SOLD_AT_AGE = timedelta(days=7)
STOCK_CHANGED_MESSAGE = "Stock changed while saving. Check the quantities and try again."
ALREADY_VOIDED_MESSAGE = "This sale was already voided."


def _bad(message: str) -> ApiError:
    return ApiError(HTTPStatus.BAD_REQUEST, message)


def _lines(body: dict[str, Any]) -> list[dict[str, Any]]:
    raw = body.get("lines")
    if not isinstance(raw, list) or not raw:
        raise _bad("add at least one line")
    if len(raw) > MAX_LINES:
        raise _bad(f"a sale can have at most {MAX_LINES} lines. Split it into two sales.")
    for line_no, entry in enumerate(raw, start=1):
        if not isinstance(entry, dict):
            raise _bad(f"line {line_no} must be an object")
    return raw


def _charged(entry: dict[str, Any], standard: int) -> int:
    """SELL-2: the charged price defaults to the standard price. For a loose item it is for the item's price_grams."""
    if entry.get("charged_price_paise") is None:
        return standard
    return validate.integer(entry, "charged_price_paise", minimum=0, maximum=items.MAX_PRICE_PAISE)


def _bill_discount(body: dict[str, Any], subtotal: int) -> int:
    """SELL-11: a rupee amount off the whole bill. Missing or null means no bill discount."""
    if body.get("bill_discount_paise") is None:
        return 0
    # The upper bound is the largest possible bill, so the message below is the one a worker sees.
    discount = validate.integer(
        body, "bill_discount_paise", minimum=0, maximum=MAX_LINES * items.MAX_PRICE_PAISE * MAX_QUANTITY
    )
    if discount > subtotal:
        raise _bad("bill discount can't be more than the bill")
    return discount


def _record(
    item: dict[str, Any], pack_size: str, line_no: int, quantity: int, standard: int, charged: int, total: int
) -> dict[str, Any]:
    return {
        "line_no": line_no,
        "item_id": item["id"],
        "item_name": item["name"],
        "pack_size": pack_size,
        "quantity": quantity,
        "standard_price_paise": standard,
        "charged_price_paise": charged,
        "line_total_paise": total,
        "allocations": [],
    }


def _pack_line(item: dict[str, Any], pack_size: str, entry: dict[str, Any], line_no: int) -> dict[str, Any]:
    if entry.get("amount_paise") is not None:
        raise _bad("only items sold loose can be sold by amount. Enter a pack count instead.")
    standard = next(int(pack["price_paise"]) for pack in item["pack_sizes"] if pack["size"] == pack_size)
    quantity = validate.integer(entry, "quantity", minimum=1, maximum=MAX_QUANTITY)
    charged = _charged(entry, standard)
    return _record(item, pack_size, line_no, quantity, standard, charged, charged * quantity)


def _loose_line(item: dict[str, Any], entry: dict[str, Any], line_no: int) -> dict[str, Any]:
    """SELL-8 by weight (quantity in grams) or SELL-9 by amount (amount_paise). The amount is what the customer pays."""
    by_weight = entry.get("quantity") is not None
    if by_weight == (entry.get("amount_paise") is not None):
        raise _bad("send either quantity (grams) or amount_paise (paise) for a loose item, not both or neither")
    standard, ref_grams = items.loose_price(item)
    charged = _charged(entry, standard)
    if by_weight:
        grams = validate.integer(entry, "quantity", minimum=1, maximum=MAX_LOOSE_GRAMS)
        line = _record(
            item,
            items.LOOSE,
            line_no,
            grams,
            standard,
            charged,
            items.money_for(items.LOOSE, grams, charged, ref_grams),
        )
    else:
        amount = validate.integer(entry, "amount_paise", minimum=1, maximum=items.MAX_PRICE_PAISE)
        if charged == 0:
            raise _bad("a free loose item can't be sold by amount. Enter a weight instead.")
        grams = amount * ref_grams // charged  # rounded down, so the shop never gives more than it charges for
        if grams < 1:
            raise _bad("that amount buys less than 1 g at this price")
        if grams > MAX_LOOSE_GRAMS:
            raise _bad(f"that amount buys more than {MAX_LOOSE_GRAMS} g. Split it into two lines.")
        line = _record(item, items.LOOSE, line_no, grams, standard, charged, amount)
    line["price_grams"] = ref_grams  # the weight the standard and charged prices are for
    return line


def _line(entry: dict[str, Any], line_no: int) -> dict[str, Any]:
    item = items.active_item(validate.text(entry, "item_id", max_len=64))
    pack_size = entry.get("pack_size")
    if pack_size not in items.pack_options(item):
        raise _bad(f"{item['name']} is sold {items.sold_as(item)}, not {pack_size}")
    if pack_size == items.LOOSE:
        return _loose_line(item, entry, line_no)
    return _pack_line(item, pack_size, entry, line_no)


def line_discount_paise(line: dict[str, Any]) -> int:
    """PL-3: standard price minus charged price, never negative, times the quantity sold. A loose line's prices are for its price_grams (1000 if missing)."""
    off = max(0, int(line["standard_price_paise"]) - int(line["charged_price_paise"]))
    return items.money_for(
        line["pack_size"], int(line["quantity"]), off, int(line.get("price_grams", items.DEFAULT_PRICE_GRAMS))
    )


def bill_discount_shares(sale: dict[str, Any]) -> list[int]:
    """SELL-11: the sale's bill discount split over its lines in proportion to line_total_paise, in whole paise.
    Each line gets the floor of its exact share. The leftover paise go one each to the lines with the largest
    remainders (ties: earlier line first). The shares add up to the bill discount, and each share is at most its line total when the bill discount is at most the subtotal."""
    totals = [int(line["line_total_paise"]) for line in sale["lines"]]
    subtotal = sum(totals)
    bill = int(sale.get("bill_discount_paise", 0))  # sales saved before SELL-11 have no bill discount
    if subtotal == 0:
        return [0] * len(totals)
    shares = [bill * total // subtotal for total in totals]
    by_remainder = sorted(range(len(totals)), key=lambda i: -(bill * totals[i] % subtotal))
    for i in by_remainder[: bill - sum(shares)]:
        shares[i] += 1
    return shares


def _allocate(lines: list[dict[str, Any]]) -> None:
    """SELL-5: fill each line from the oldest batches first. Expired batches are skipped (EXP-5).
    Raises 409 before any write when stock is short. Loose lines are filled in grams."""
    pools: dict[tuple[str, str], list[dict[str, Any]]] = {}
    taken: Counter[str] = Counter()  # packs or grams this sale already takes from each batch
    day = expiry.today()
    for line in lines:
        key = (line["item_id"], line["pack_size"])
        if key not in pools:
            pools[key] = purchases.open_batches(*key)
        free = [
            (batch["id"], int(batch["quantity_left"]) - taken[batch["id"]])
            for batch in pools[key]
            if expiry.is_sellable(batch["expiry_date"], day)
        ]
        free = [(batch_id, left) for batch_id, left in free if left > 0]
        available = sum(left for _, left in free)
        if line["quantity"] > available:
            loose = line["pack_size"] == items.LOOSE
            label = line["item_name"] if loose else f"{line['item_name']} {line['pack_size']}"
            left_field = "grams_left" if loose else "packs_left"
            shortfall = {"item_id": line["item_id"], "pack_size": line["pack_size"], left_field: available}
            raise ApiError(
                HTTPStatus.CONFLICT,
                f"Only {items.quantity_text(available, line['pack_size'])} of {label} left.",
                stock=shortfall,
            )
        remaining = line["quantity"]
        for batch_id, left in free:
            if remaining == 0:
                break
            take = min(left, remaining)
            line["allocations"].append({"batch_id": batch_id, "quantity": take})
            taken[batch_id] += take
            remaining -= take


def _packs_by_batch(lines: list[dict[str, Any]]) -> Counter[str]:
    """One batch can serve several lines. DynamoDB rejects two writes to one item in a transaction, so sum them."""
    packs: Counter[str] = Counter()
    for line in lines:
        for allocation in line["allocations"]:
            packs[allocation["batch_id"]] += int(allocation["quantity"])
    return packs


def stock_update(batch_id: str, packs: int, *, take: bool, expect_left: int | None = None) -> dict[str, Any]:
    """A sale or wastage takes packs (or grams) and must never leave a batch below zero (SELL-7, WASTE-1). A void gives them back.
    expect_left: a stock count fails if the batch changed since it was read (STOCK-3)."""
    table = db.table(purchases.BATCH).name
    if take:
        condition = "quantity_left >= :q AND deleted = :no"
        values: dict[str, Any] = {":q": packs, ":no": False}
        if expect_left is not None:
            condition += " AND quantity_left = :expected"
            values[":expected"] = expect_left
        return {
            "Update": {
                "TableName": table,
                "Key": {"id": batch_id},
                "UpdateExpression": "SET quantity_left = quantity_left - :q",
                "ConditionExpression": condition,
                "ExpressionAttributeValues": values,
            }
        }
    return {
        "Update": {
            "TableName": table,
            "Key": {"id": batch_id},
            "UpdateExpression": "SET quantity_left = quantity_left + :q",
            "ConditionExpression": "deleted = :no",
            "ExpressionAttributeValues": {":q": packs, ":no": False},
        }
    }


def _totals(sales: list[dict[str, Any]]) -> dict[str, Any]:
    live = [sale for sale in sales if not sale["deleted"]]
    return {
        "count": len(live),
        "total_paise": sum(int(sale["total_paise"]) for sale in live),
        "discount_paise": sum(int(sale["discount_paise"]) for sale in live),
        "by_mode": {
            mode: sum(int(s["total_paise"]) for s in live if s["payment_mode"] == mode) for mode in PAYMENT_MODES
        },
    }


def _load(sale_id: str) -> dict[str, Any]:
    sale = db.get_item(ENTITY, sale_id)
    if sale is None:
        raise ApiError(HTTPStatus.NOT_FOUND, "sale not found")
    return sale


def create_sale(event: Event) -> Response:
    user: User = current_user(event)
    body = json_body(event)
    sold_at = validate.moment(body, "sold_at", max_past=MAX_SOLD_AT_AGE)
    payment_mode = validate.choice(body, "payment_mode", PAYMENT_MODES)
    lines = []
    for line_no, entry in enumerate(_lines(body), start=1):
        try:
            lines.append(_line(entry, line_no))
        except ApiError as error:
            raise ApiError(error.status, f"line {line_no}: {error.message}") from None
    subtotal = sum(line["line_total_paise"] for line in lines)
    bill_discount = _bill_discount(body, subtotal)
    _allocate(lines)
    packs = _packs_by_batch(lines)
    if len(packs) > MAX_BATCHES:
        raise _bad(f"a sale can use at most {MAX_BATCHES} batches. Split it into two sales.")
    sale = {
        "id": db.new_id(),
        "sold_at": sold_at,
        "sale_date": db.ist_date(sold_at),
        "payment_mode": payment_mode,
        "lines": lines,
        "subtotal_paise": subtotal,
        "bill_discount_paise": bill_discount,
        "total_paise": subtotal - bill_discount,
        "discount_paise": sum(line_discount_paise(line) for line in lines) + bill_discount,
        "deleted": False,
    }
    saved = db.save_with_audit(
        kind=ENTITY,
        item=sale,
        old=None,
        actor=user.username,
        action="create",
        extra=[stock_update(batch_id, count, take=True) for batch_id, count in packs.items()],
        extra_conflict=STOCK_CHANGED_MESSAGE,
    )
    return json_response(HTTPStatus.CREATED, saved)


def list_sales(event: Event) -> Response:
    current_user(event)
    query = event.get("queryStringParameters") or {}
    start, end = validate.date_range(query, default_days=1)
    # shortcut: filtered scan on sale_date, fine for a few thousand sales, add a date-keyed index when it grows.
    condition = Attr("sale_date").between(start, end)
    if not validate.flag(query, "include_deleted"):
        condition &= Attr("deleted").eq(False)
    if validate.flag(query, "discounted"):
        condition &= Attr("discount_paise").gt(0)
    rows = sorted(db.scan_all(ENTITY, condition=condition), key=lambda sale: sale["sold_at"], reverse=True)
    return json_response(HTTPStatus.OK, {"sales": rows, "totals": _totals(rows)})


def get_sale(event: Event) -> Response:
    current_user(event)
    return json_response(HTTPStatus.OK, _load(path_param(event, "id")))


def void_sale(event: Event) -> Response:
    """AUD-2: a wrong sale is voided, never edited. The packs go back to the batches they came from."""
    user = current_user(event)
    require_owner(user)
    old = _load(path_param(event, "id"))
    if old["deleted"]:
        raise ApiError(HTTPStatus.CONFLICT, ALREADY_VOIDED_MESSAGE)
    validate.expect_version({"version": validate.query_version(event.get("queryStringParameters") or {})}, old)
    saved = db.save_with_audit(
        kind=ENTITY,
        item={**old, "deleted": True},
        old=old,
        actor=user.username,
        action="void",
        extra=[stock_update(batch_id, count, take=False) for batch_id, count in _packs_by_batch(old["lines"]).items()],
    )
    return json_response(HTTPStatus.OK, saved)


def stock(event: Event) -> Response:
    """SELL-7, STOCK-2, EXP-5: sellable packs left per item and pack size, expired packs kept apart, and the items that are low or out.
    Loose stock is in grams (grams_left, expired_grams, unit g). Packed rows have no unit field: they are packs."""
    current_user(event)
    day = expiry.today()
    condition = Attr("deleted").eq(False) & Attr("quantity_left").gt(0)
    rows = db.scan_all(
        purchases.BATCH, fields=("item_id", "pack_size", "quantity_left", "expiry_date"), condition=condition
    )
    packs: Counter[tuple[str, str]] = Counter()
    expired: Counter[tuple[str, str]] = Counter()
    per_item: Counter[str] = Counter()  # sellable packs per item: the low alert counts packs only
    in_stock: set[str] = set()  # items with any sellable packs or grams: only these are not out
    for row in rows:
        key, left = (row["item_id"], row["pack_size"]), int(row["quantity_left"])
        if expiry.is_sellable(row["expiry_date"], day):
            packs[key] += left
            in_stock.add(row["item_id"])
            if row["pack_size"] != items.LOOSE:
                per_item[row["item_id"]] += left
        else:
            expired[key] += left
    body = []
    for i, p in sorted(packs.keys() | expired.keys()):
        if p == items.LOOSE:
            body.append(
                {
                    "item_id": i,
                    "pack_size": p,
                    "unit": "g",
                    "grams_left": packs[(i, p)],
                    "expired_grams": expired[(i, p)],
                }
            )
        else:
            body.append({"item_id": i, "pack_size": p, "packs_left": packs[(i, p)], "expired_packs": expired[(i, p)]})
    low = []
    for item in db.scan_all(items.ENTITY, fields=("id", "active", "low_stock_threshold")):
        left, threshold = per_item[item["id"]], int(item["low_stock_threshold"])
        # Threshold 0 means no low alert, but out of stock always shows. Merged items are inactive, so active drops them.
        if item["active"] and (item["id"] not in in_stock or (threshold and 0 < left <= threshold)):
            low.append(item["id"])
    return json_response(HTTPStatus.OK, {"stock": body, "low": sorted(low)})
