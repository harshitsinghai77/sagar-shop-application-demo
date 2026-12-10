"""Sell entries, voids and stock per item and pack size (SELL-1 to SELL-7, AUD-1, AUD-2). Spec: docs/m3-sell-entry.md."""

from collections import Counter
from datetime import timedelta
from http import HTTPStatus
from typing import Any

from boto3.dynamodb.conditions import Attr

from backend import db, expiry, items, purchases, validate
from backend.web import ApiError, Event, Response, User, current_user, json_body, json_response, path_param, require_owner

ENTITY = "SALE"
PAYMENT_MODES = ("cash", "upi", "card")
MAX_LINES = 30  # DynamoDB allows 100 items per transaction: 3 audit and sale writes plus up to 90 batch updates.
MAX_BATCHES = 90
MAX_QUANTITY = 1_000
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


def _line(entry: dict[str, Any], line_no: int) -> dict[str, Any]:
    """SELL-2: the standard price comes from the item, the charged price defaults to it."""
    item = items.active_item(validate.text(entry, "item_id", max_len=64))
    prices = {pack["size"]: int(pack["price_paise"]) for pack in item["pack_sizes"]}
    pack_size = entry.get("pack_size")
    if not isinstance(pack_size, str) or pack_size not in prices:
        raise _bad(f"{item['name']} is sold in {', '.join(prices)}, not {pack_size}")
    quantity = validate.integer(entry, "quantity", minimum=1, maximum=MAX_QUANTITY)
    standard = prices[pack_size]
    charged = standard
    if entry.get("charged_price_paise") is not None:
        charged = validate.integer(entry, "charged_price_paise", minimum=0, maximum=items.MAX_PRICE_PAISE)
    return {
        "line_no": line_no,
        "item_id": item["id"],
        "item_name": item["name"],
        "pack_size": pack_size,
        "quantity": quantity,
        "standard_price_paise": standard,
        "charged_price_paise": charged,
        "line_total_paise": charged * quantity,
        "allocations": [],
    }


def _allocate(lines: list[dict[str, Any]]) -> None:
    """SELL-5: fill each line from the oldest batches first. Expired batches are skipped (EXP-5).
    Raises 409 before any write when stock is short."""
    pools: dict[tuple[str, str], list[dict[str, Any]]] = {}
    taken: Counter[str] = Counter()  # packs this sale already takes from each batch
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
            shortfall = {"item_id": line["item_id"], "pack_size": line["pack_size"], "packs_left": available}
            noun = "pack" if available == 1 else "packs"
            raise ApiError(
                HTTPStatus.CONFLICT,
                f"Only {available} {noun} of {line['item_name']} {line['pack_size']} left.",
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
    """A sale or wastage takes packs and must never leave a batch below zero (SELL-7, WASTE-1). A void gives them back.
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
        "by_mode": {mode: sum(int(s["total_paise"]) for s in live if s["payment_mode"] == mode) for mode in PAYMENT_MODES},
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
        "total_paise": sum(line["line_total_paise"] for line in lines),
        "discount_paise": sum(
            max(0, line["standard_price_paise"] - line["charged_price_paise"]) * line["quantity"] for line in lines
        ),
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
    """SELL-7, STOCK-2, EXP-5: sellable packs left per item and pack size, expired packs kept apart, and the items that are low or out."""
    current_user(event)
    day = expiry.today()
    condition = Attr("deleted").eq(False) & Attr("quantity_left").gt(0)
    rows = db.scan_all(
        purchases.BATCH, fields=("item_id", "pack_size", "quantity_left", "expiry_date"), condition=condition
    )
    packs: Counter[tuple[str, str]] = Counter()
    expired: Counter[tuple[str, str]] = Counter()
    per_item: Counter[str] = Counter()  # sellable packs only: the low-stock rule uses these
    for row in rows:
        key, left = (row["item_id"], row["pack_size"]), int(row["quantity_left"])
        if expiry.is_sellable(row["expiry_date"], day):
            packs[key] += left
            per_item[row["item_id"]] += left
        else:
            expired[key] += left
    body = [
        {"item_id": i, "pack_size": p, "packs_left": packs[(i, p)], "expired_packs": expired[(i, p)]}
        for (i, p) in sorted(packs.keys() | expired.keys())
    ]
    low = []
    for item in db.scan_all(items.ENTITY, fields=("id", "active", "low_stock_threshold")):
        left, threshold = per_item[item["id"]], int(item["low_stock_threshold"])
        # Threshold 0 means no low alert, but out of stock always shows. Merged items are inactive, so active drops them.
        if item["active"] and (left == 0 or (threshold and left <= threshold)):
            low.append(item["id"])
    return json_response(HTTPStatus.OK, {"stock": body, "low": sorted(low)})
