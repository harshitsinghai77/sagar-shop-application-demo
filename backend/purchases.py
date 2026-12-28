"""Buy entries and their stock batches (BUY-1 to BUY-5, AUD-1, AUD-2). Spec: docs/m2-buy-entry.md."""

from datetime import date, timedelta
from http import HTTPStatus
from typing import Any

from boto3.dynamodb.conditions import Attr

from backend import db, items, validate, vendors
from backend.web import ApiError, Event, Response, User, current_user, json_body, json_response, path_param

ENTITY = "PURCHASE"
BATCH = "BATCH"
MAX_LINES = 40  # DynamoDB allows 100 items per transaction: 3 audit and purchase writes plus 40 batches.
MAX_COST_PAISE = 10_000_000  # Rs 1,00,000 per pack or per kg
MAX_PAST = timedelta(days=60)
DEFAULT_RANGE_DAYS = 30
PAYMENT_TYPES = ("on_delivery", "credit")
PAYMENT_STATUSES = ("paid", "unpaid")
COST_KEYS = ("cost_paise", "cost_per_kg_paise")  # cost_paise per pack, cost_per_kg_paise for loose batches
COST_FIELDS = frozenset({*COST_KEYS, "line_total_paise", "total_paise", "unpaid_total_paise", "loss_paise"})
DELETED_MESSAGE = "This buy was deleted, so it can't be changed."
ALREADY_DELETED_MESSAGE = "This buy was already deleted."
STOCK_USED_MESSAGE = "Some of this stock was already sold or wasted, so this buy can't be deleted."


def cost_key(pack_size: str) -> str:
    return "cost_per_kg_paise" if pack_size == items.LOOSE else "cost_paise"


def unit_cost(batch: dict[str, Any]) -> int:
    """Cost of one pack, or of one kg for a loose batch, in paise."""
    return int(batch[cost_key(batch["pack_size"])])


def for_user(user: User, body: Any) -> Any:
    """Owners get the body as stored. Staff get it with every cost field removed, at any depth."""
    return body if user.is_owner else _without_costs(body)


def _without_costs(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _without_costs(inner) for key, inner in value.items() if key not in COST_FIELDS}
    if isinstance(value, list):
        return [_without_costs(inner) for inner in value]
    return value


def _bad(message: str) -> ApiError:
    return ApiError(HTTPStatus.BAD_REQUEST, message)


def _payment(body: dict[str, Any], arrival_date: str, old: dict[str, Any] | None = None) -> dict[str, Any]:
    """BUY-3: paid_on defaults to the arrival day when paid, and must be empty while unpaid.
    An update that omits paid_on keeps the stored date."""
    status = validate.choice(body, "payment_status", PAYMENT_STATUSES)
    paid_on = validate.iso_date(body, "paid_on", required=False)
    if status == "paid":
        if old is not None and "paid_on" not in body:
            paid_on = old.get("paid_on")
        paid_on = paid_on or arrival_date
    elif paid_on is not None:
        raise _bad("paid_on must be empty while the buy is unpaid")
    return {
        "payment_type": validate.choice(body, "payment_type", PAYMENT_TYPES),
        "payment_status": status,
        "paid_on": paid_on,
    }


def _active_vendor(vendor_id: str) -> dict[str, Any]:
    vendor = db.get_item(vendors.ENTITY, vendor_id)
    if vendor is None:
        raise _bad("vendor not found")
    if not vendor["active"]:
        raise _bad(f"{vendor['name']} is inactive. Reactivate it or pick another vendor.")
    return vendor


def _entries(body: dict[str, Any]) -> list[dict[str, Any]]:
    raw = body.get("lines")
    if not isinstance(raw, list) or not raw:
        raise _bad("add at least one line")
    if len(raw) > MAX_LINES:
        raise _bad(f"a buy can have at most {MAX_LINES} lines. Split it into two buys.")
    for line_no, entry in enumerate(raw, start=1):
        if not isinstance(entry, dict):
            raise _bad(f"line {line_no} must be an object")
    return raw


def _line(entry: dict[str, Any], line_no: int, arrived_at: str, arrival_date: str, batch_id: str) -> dict[str, Any]:
    item = items.active_item(validate.text(entry, "item_id", max_len=64))
    pack_size = entry.get("pack_size")
    if pack_size not in items.pack_options(item):
        raise _bad(f"{item['name']} is sold {items.sold_as(item)}, not {pack_size}")
    quantity = validate.integer(entry, "quantity", minimum=1, maximum=items.quantity_max(pack_size))
    key = cost_key(pack_size)
    cost = validate.integer(entry, key, minimum=1, maximum=MAX_COST_PAISE)
    default_expiry = date.fromisoformat(arrival_date) + timedelta(days=int(item["shelf_life_days"]))
    expiry_date = validate.iso_date(entry, "expiry_date", required=False) or default_expiry.isoformat()
    if expiry_date < arrival_date:
        raise _bad(f"expiry_date can't be before the arrival date {arrival_date}")
    return {
        "line_no": line_no,
        "item_id": item["id"],
        "item_name": item["name"],
        "pack_size": pack_size,
        "quantity": quantity,
        key: cost,
        "line_total_paise": items.money_for(pack_size, quantity, cost),
        "expiry_date": expiry_date,
        "batch_id": batch_id,
    }


def _batch(line: dict[str, Any], head: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": line["batch_id"],
        "item_id": line["item_id"],
        "item_name": line["item_name"],
        "pack_size": line["pack_size"],
        "purchase_id": head["id"],
        "line_no": line["line_no"],
        "vendor_id": head["vendor_id"],
        "vendor_name": head["vendor_name"],
        "arrived_at": head["arrived_at"],
        "expiry_date": line["expiry_date"],
        "quantity": line["quantity"],
        "quantity_left": line["quantity"],
        **{key: line[key] for key in COST_KEYS if key in line},
        "deleted": False,
        "version": 1,
    }


def _insert_batch(batch: dict[str, Any]) -> dict[str, Any]:
    return {
        "Put": {"TableName": db.table(BATCH).name, "Item": batch, "ConditionExpression": "attribute_not_exists(id)"}
    }


def _retire_batch(line: dict[str, Any]) -> dict[str, Any]:
    """Soft delete of one batch. Fails unless no stock of it has been sold or wasted."""
    return {
        "Update": {
            "TableName": db.table(BATCH).name,
            "Key": {"id": line["batch_id"]},
            "UpdateExpression": "SET #d = :yes, #ql = :zero, #v = #v + :one",
            "ConditionExpression": "#ql = #q AND #d = :no",
            "ExpressionAttributeNames": {"#d": "deleted", "#ql": "quantity_left", "#q": "quantity", "#v": "version"},
            "ExpressionAttributeValues": {":yes": True, ":no": False, ":zero": 0, ":one": 1},
        }
    }


def _load(purchase_id: str) -> dict[str, Any]:
    purchase = db.get_item(ENTITY, purchase_id)
    if purchase is None:
        raise ApiError(HTTPStatus.NOT_FOUND, "buy not found")
    return purchase


def _batches_of(purchase: dict[str, Any]) -> list[dict[str, Any]]:
    batches = []
    for line in purchase["lines"]:
        found = db.table(BATCH).get_item(Key={"id": line["batch_id"]}, ConsistentRead=True)
        if "Item" in found:
            batches.append(found["Item"])
    return batches


def open_batches(item_id: str | None = None, pack_size: str | None = None) -> list[dict[str, Any]]:
    """Batches with stock left, oldest arrival first. Sales take stock in this order (SELL-5)."""
    # shortcut: full scan per lookup, fine for a few thousand batches, archive sold-out batches or add an item-keyed table if it grows.
    condition = Attr("deleted").eq(False) & Attr("quantity_left").gt(0)
    if item_id:
        condition &= Attr("item_id").eq(item_id)
    if pack_size:
        condition &= Attr("pack_size").eq(pack_size)
    return sorted(db.scan_all(BATCH, condition=condition), key=lambda batch: (batch["arrived_at"], batch["id"]))


def create_purchase(event: Event) -> Response:
    user = current_user(event)
    body = json_body(event)
    vendor = _active_vendor(validate.text(body, "vendor_id", max_len=64))
    arrived_at = validate.moment(body, "arrived_at", max_past=MAX_PAST)
    arrival_date = db.ist_date(arrived_at)
    payment = _payment(body, arrival_date)
    bill_number = validate.text(body, "bill_number", required=False, max_len=40)
    head = {"id": db.new_id(), "vendor_id": vendor["id"], "vendor_name": vendor["name"], "arrived_at": arrived_at}
    lines, batches = [], []
    for line_no, entry in enumerate(_entries(body), start=1):
        batch_id = db.new_id()
        try:
            line = _line(entry, line_no, arrived_at, arrival_date, batch_id)
        except ApiError as error:
            raise ApiError(error.status, f"line {line_no}: {error.message}") from None
        lines.append(line)
        batches.append(_batch(line, head))
    purchase = {
        **head,
        "arrival_date": arrival_date,
        **payment,
        "bill_number": bill_number,
        "lines": lines,
        "total_paise": sum(line["line_total_paise"] for line in lines),
        "deleted": False,
    }
    saved = db.save_with_audit(
        kind=ENTITY,
        item=purchase,
        old=None,
        actor=user.username,
        action="create",
        extra=[_insert_batch(batch) for batch in batches],
    )
    return json_response(HTTPStatus.CREATED, for_user(user, {**saved, "batches": batches}))


def list_purchases(event: Event) -> Response:
    user = current_user(event)
    query = event.get("queryStringParameters") or {}
    start, end = validate.date_range(query, default_days=DEFAULT_RANGE_DAYS)
    vendor_id = validate.text(query, "vendor_id", required=False, max_len=64)
    # shortcut: scan with a filter on arrival_date, fine for a few thousand buys, add a date-keyed index when it grows.
    condition = Attr("arrival_date").between(start, end)
    if vendor_id:
        condition &= Attr("vendor_id").eq(vendor_id)
    if not validate.flag(query, "include_deleted"):
        condition &= Attr("deleted").eq(False)
    rows = sorted(db.scan_all(ENTITY, condition=condition), key=lambda p: p["arrived_at"], reverse=True)
    body: dict[str, Any] = {"purchases": [for_user(user, purchase) for purchase in rows]}
    if user.is_owner:
        body["unpaid_total_paise"] = sum(
            int(p["total_paise"]) for p in rows if not p["deleted"] and p["payment_status"] == "unpaid"
        )
    return json_response(HTTPStatus.OK, body)


def get_purchase(event: Event) -> Response:
    user = current_user(event)
    purchase = _load(path_param(event, "id"))
    return json_response(HTTPStatus.OK, for_user(user, {**purchase, "batches": _batches_of(purchase)}))


def update_purchase(event: Event) -> Response:
    """BUY-3, AUD-4: header and payment only. Lines and stock never change after the buy is saved."""
    user = current_user(event)
    old = _load(path_param(event, "id"))
    body = json_body(event)
    if old["deleted"]:
        raise ApiError(HTTPStatus.CONFLICT, DELETED_MESSAGE)
    validate.expect_version(body, old)
    payment = _payment(body, old["arrival_date"], old)
    bill_number = (
        validate.text(body, "bill_number", required=False, max_len=40) if "bill_number" in body else old["bill_number"]
    )
    became_paid = old["payment_status"] == "unpaid" and payment["payment_status"] == "paid"
    saved = db.save_with_audit(
        kind=ENTITY,
        item={**old, **payment, "bill_number": bill_number},
        old=old,
        actor=user.username,
        action="mark_paid" if became_paid else "update",
    )
    return json_response(HTTPStatus.OK, for_user(user, saved))


def delete_purchase(event: Event) -> Response:
    """AUD-2: soft delete. Allowed only while none of the buy's stock has been used."""
    user = current_user(event)
    old = _load(path_param(event, "id"))
    if old["deleted"]:
        raise ApiError(HTTPStatus.CONFLICT, ALREADY_DELETED_MESSAGE)
    validate.expect_version({"version": validate.query_version(event.get("queryStringParameters") or {})}, old)
    saved = db.save_with_audit(
        kind=ENTITY,
        item={**old, "deleted": True},
        old=old,
        actor=user.username,
        action="delete",
        extra=[_retire_batch(line) for line in old["lines"]],
        extra_conflict=STOCK_USED_MESSAGE,
    )
    return json_response(HTTPStatus.OK, for_user(user, saved))


def list_batches(event: Event) -> Response:
    """Batches with stock left, oldest first. The M3 sale reads the same key to sell oldest first."""
    user = current_user(event)
    query = event.get("queryStringParameters") or {}
    item_id = validate.text(query, "item_id", required=False, max_len=64)
    pack_size = validate.text(query, "pack_size", required=False, max_len=10)
    rows = open_batches(item_id, pack_size)
    return json_response(HTTPStatus.OK, {"batches": [for_user(user, batch) for batch in rows]})
