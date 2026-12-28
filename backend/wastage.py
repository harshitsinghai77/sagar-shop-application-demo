"""Wastage per batch and stock counts (WASTE-1 to WASTE-5, AUD-1, AUD-2). Spec: docs/m4-stock-wastage.md."""

from datetime import timedelta
from http import HTTPStatus
from typing import Any

from boto3.dynamodb.conditions import Attr

from backend import db, items, purchases, sales, validate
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

ENTITY = "WASTE"
REASONS = ("damaged", "expired", "spoiled", "staff_error", "customer_return", "other", "count_difference")
COUNT_REASON = "count_difference"
DEFAULT_RANGE_DAYS = 30
MAX_WASTED_AT_AGE = timedelta(days=7)
STOCK_CHANGED_MESSAGE = "Stock changed while saving. Check the quantities and try again."
ALREADY_VOIDED_MESSAGE = "This wastage entry was already voided."


def _bad(message: str) -> ApiError:
    return ApiError(HTTPStatus.BAD_REQUEST, message)


def _live_batch(batch_id: str) -> dict[str, Any]:
    batch = db.get_item(purchases.BATCH, batch_id)
    if batch is None or batch["deleted"]:
        raise _bad("batch not found")
    return batch


def _count_difference(body: dict[str, Any], left: int, pack_size: str) -> int:
    """WASTE-5 / STOCK-3: the packs wasted are the packs left minus the packs counted."""
    counted = validate.integer(body, "counted", minimum=0, maximum=items.quantity_max(pack_size))
    if counted > left:
        raise _bad("The count is higher than the stock. Enter a buy to add stock.")
    if counted == left:
        raise _bad("The count matches the stock. Nothing to record.")
    return left - counted


def _totals(user: User, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Packs and grams are never added together: loose batches count in grams."""
    live = [row for row in rows if not row["deleted"]]
    packed = [row for row in live if row["pack_size"] != items.LOOSE]
    loose = [row for row in live if row["pack_size"] == items.LOOSE]
    totals: dict[str, Any] = {
        "count": len(live),
        "packs": sum(int(row["quantity"]) for row in packed),
        "grams": sum(int(row["quantity"]) for row in loose),
        "by_reason": {reason: sum(int(r["quantity"]) for r in packed if r["reason"] == reason) for reason in REASONS},
        "grams_by_reason": {
            reason: sum(int(r["quantity"]) for r in loose if r["reason"] == reason) for reason in REASONS
        },
    }
    if user.is_owner:
        totals["loss_paise"] = sum(int(row["loss_paise"]) for row in live)
    return totals


def _load(entry_id: str) -> dict[str, Any]:
    entry = db.get_item(ENTITY, entry_id)
    if entry is None:
        raise ApiError(HTTPStatus.NOT_FOUND, "wastage entry not found")
    return entry


def create_wastage(event: Event) -> Response:
    user = current_user(event)
    body = json_body(event)
    reason = validate.choice(body, "reason", REASONS)
    if reason == COUNT_REASON:
        require_owner(user)
    note = validate.text(body, "note", required=False, max_len=200)
    wasted_at = validate.moment(body, "wasted_at", max_past=MAX_WASTED_AT_AGE)
    batch = _live_batch(validate.text(body, "batch_id", max_len=64))
    left = int(batch["quantity_left"])
    pack_size = batch["pack_size"]
    if reason == COUNT_REASON:
        quantity = _count_difference(body, left, pack_size)
    else:
        quantity = validate.integer(body, "quantity", minimum=1, maximum=items.quantity_max(pack_size))
    if quantity > left:
        raise ApiError(HTTPStatus.CONFLICT, f"Only {items.quantity_text(left, pack_size)} left in this batch.")
    unit_cost = purchases.unit_cost(batch)
    entry = {
        "id": db.new_id(),
        "batch_id": batch["id"],
        "item_id": batch["item_id"],
        "item_name": batch["item_name"],
        "pack_size": pack_size,
        "vendor_id": batch["vendor_id"],
        "vendor_name": batch["vendor_name"],
        "purchase_id": batch["purchase_id"],
        "quantity": quantity,
        "reason": reason,
        "note": note,
        purchases.cost_key(pack_size): unit_cost,
        "loss_paise": items.money_for(pack_size, quantity, unit_cost),
        "wasted_at": wasted_at,
        "wasted_date": db.ist_date(wasted_at),
        "deleted": False,
    }
    saved = db.save_with_audit(
        kind=ENTITY,
        item=entry,
        old=None,
        actor=user.username,
        action="create",
        extra=[
            sales.stock_update(batch["id"], quantity, take=True, expect_left=left if reason == COUNT_REASON else None)
        ],
        extra_conflict=STOCK_CHANGED_MESSAGE,
    )
    return json_response(HTTPStatus.CREATED, purchases.for_user(user, saved))


def list_wastage(event: Event) -> Response:
    user = current_user(event)
    query = event.get("queryStringParameters") or {}
    start, end = validate.date_range(query, default_days=DEFAULT_RANGE_DAYS)
    # shortcut: filtered scan on wasted_date, fine for a few thousand entries, add a date-keyed index when it grows.
    condition = Attr("wasted_date").between(start, end)
    if not validate.flag(query, "include_deleted"):
        condition &= Attr("deleted").eq(False)
    rows = sorted(db.scan_all(ENTITY, condition=condition), key=lambda row: row["wasted_at"], reverse=True)
    body = {"wastage": [purchases.for_user(user, row) for row in rows], "totals": _totals(user, rows)}
    return json_response(HTTPStatus.OK, body)


def get_wastage(event: Event) -> Response:
    user = current_user(event)
    return json_response(HTTPStatus.OK, purchases.for_user(user, _load(path_param(event, "id"))))


def void_wastage(event: Event) -> Response:
    """AUD-2: a wrong entry is voided, never edited. The packs go back to the batch they came from."""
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
        extra=[sales.stock_update(old["batch_id"], int(old["quantity"]), take=False)],
    )
    return json_response(HTTPStatus.OK, saved)
