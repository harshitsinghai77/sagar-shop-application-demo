"""Customer complaints about bought items, linked to the batch when known (COMP-1 to COMP-4, AUD-1). Spec: docs/m5-expiry-complaints.md."""

from collections import Counter
from datetime import timedelta
from http import HTTPStatus
from typing import Any

from boto3.dynamodb.conditions import Attr

from backend import db, items, purchases, validate
from backend.web import ApiError, Event, Response, current_user, json_body, json_response, path_param

ENTITY = "COMPLAINT"
STATUSES = ("open", "resolved")
MAX_PAST = timedelta(days=60)
DESCRIPTION_MAX = 500
NOTE_MAX = 500
NO_BATCH: dict[str, Any] = {
    "batch_id": None,
    "pack_size": None,
    "vendor_id": None,
    "vendor_name": None,
    "batch_arrived_at": None,
}
BATCH_LINK_FIELDS = tuple(NO_BATCH)
BATCH_CHOICE_FIELDS = (
    "id",
    "pack_size",
    "arrived_at",
    "expiry_date",
    "vendor_id",
    "vendor_name",
    "quantity",
    "quantity_left",
)


def _bad(message: str) -> ApiError:
    return ApiError(HTTPStatus.BAD_REQUEST, message)


def _batch_link(batch_id: str, item_id: str) -> dict[str, Any]:
    """COMP-1: a complaint links to a live batch of its own item, and copies the batch details it shows."""
    batch = db.get_item(purchases.BATCH, batch_id)
    if batch is None or batch["deleted"] or batch["item_id"] != item_id:
        raise _bad("batch not found for this item")
    return {
        "batch_id": batch["id"],
        "pack_size": batch["pack_size"],
        "vendor_id": batch["vendor_id"],
        "vendor_name": batch["vendor_name"],
        "batch_arrived_at": batch["arrived_at"],
    }


def _load(complaint_id: str) -> dict[str, Any]:
    complaint = db.get_item(ENTITY, complaint_id)
    if complaint is None:
        raise ApiError(HTTPStatus.NOT_FOUND, "complaint not found")
    return complaint


def create_complaint(event: Event) -> Response:
    user = current_user(event)
    body = json_body(event)
    item = db.get_item(items.ENTITY, validate.text(body, "item_id", max_len=64))
    if item is None:
        raise _bad("item not found")
    purchased_at = validate.moment(body, "purchased_at", max_past=MAX_PAST)
    if purchased_at > db.now_iso():  # both are UTC ISO strings in the same format, so string order is time order
        raise _bad("The purchase time can't be in the future.")
    batch_id = validate.text(body, "batch_id", required=False, max_len=64)
    complaint = {
        "id": db.new_id(),
        "item_id": item["id"],
        "item_name": item["name"],
        "purchased_at": purchased_at,
        "purchase_date": db.ist_date(purchased_at),
        "description": validate.text(body, "description", max_len=DESCRIPTION_MAX),
        "customer_name": validate.text(body, "customer_name", required=False, max_len=80),
        "customer_phone": validate.phone(body, "customer_phone"),
        **(_batch_link(batch_id, item["id"]) if batch_id else NO_BATCH),
        "status": "open",
        "resolution_note": "",
        "resolved_at": None,
        "resolved_by": None,
    }
    saved = db.save_with_audit(kind=ENTITY, item=complaint, old=None, actor=user.username, action="create")
    return json_response(HTTPStatus.CREATED, saved)


def list_complaints(event: Event) -> Response:
    current_user(event)
    query = event.get("queryStringParameters") or {}
    status = query.get("status")
    if status is not None and status not in STATUSES:
        raise _bad("status must be open or resolved")
    filters = {
        key: validate.text(query, key, required=False, max_len=64) for key in ("item_id", "vendor_id", "batch_id")
    }
    # shortcut: full scan filtered in Python, fine for a few thousand complaints, add a keyed query when it grows.
    matching = [c for c in db.scan_all(ENTITY) if all(not v or c[key] == v for key, v in filters.items())]
    counts = Counter(c["status"] for c in matching)
    shown = [c for c in matching if not status or c["status"] == status]
    shown.sort(key=lambda c: c["created_at"], reverse=True)
    return json_response(
        HTTPStatus.OK,
        {"complaints": shown, "counts": {s: counts.get(s, 0) for s in STATUSES}},
    )


def complaint_batches(event: Event) -> Response:
    """COMP-2: the batches of an item that were on sale at a time (default now): arrived by then and not expired on that day."""
    current_user(event)
    query = event.get("queryStringParameters") or {}
    item_id = validate.text(query, "item_id", max_len=64)
    at = validate.moment(query, "at", max_past=MAX_PAST)
    condition = (
        Attr("deleted").eq(False)
        & Attr("item_id").eq(item_id)
        & Attr("arrived_at").lte(at)
        & Attr("expiry_date").gte(db.ist_date(at))
    )
    rows = sorted(db.scan_all(purchases.BATCH, condition=condition), key=lambda b: b["arrived_at"], reverse=True)
    return json_response(
        HTTPStatus.OK,
        {"batches": [{field: batch[field] for field in BATCH_CHOICE_FIELDS} for batch in rows]},
    )


def get_complaint(event: Event) -> Response:
    current_user(event)
    return json_response(HTTPStatus.OK, _load(path_param(event, "id")))


def _next_state(body: dict[str, Any], old: dict[str, Any], actor: str) -> tuple[dict[str, Any], str]:
    """Fields after an edit, and the audit action. Omitted fields keep their stored values (COMP-3, COMP-4)."""
    if "batch_id" in body:
        batch_id = validate.text(body, "batch_id", required=False, max_len=64)
        link = _batch_link(batch_id, old["item_id"]) if batch_id else NO_BATCH
    else:
        link = {field: old[field] for field in BATCH_LINK_FIELDS}
    status = validate.choice(body, "status", STATUSES) if "status" in body else old["status"]
    note = (
        validate.text(body, "resolution_note", required=False, max_len=NOTE_MAX)
        if "resolution_note" in body
        else old["resolution_note"]
    )
    fields: dict[str, Any] = {
        "description": validate.text(body, "description", max_len=DESCRIPTION_MAX)
        if "description" in body
        else old["description"],
        "customer_name": validate.text(body, "customer_name", required=False, max_len=80)
        if "customer_name" in body
        else old["customer_name"],
        "customer_phone": validate.phone(body, "customer_phone") if "customer_phone" in body else old["customer_phone"],
        **link,
        "status": status,
        "resolution_note": note,
        "resolved_at": old["resolved_at"],
        "resolved_by": old["resolved_by"],
    }
    if status == "resolved" and not note:
        raise _bad("a resolution note is required to resolve a complaint")
    if status == old["status"]:
        return fields, "update"
    if status == "resolved":
        return {**fields, "resolved_at": db.now_iso(), "resolved_by": actor}, "resolve"
    # Reopen clears the resolution, so an open complaint shows no old note or resolver.
    return {**fields, "resolution_note": "", "resolved_at": None, "resolved_by": None}, "reopen"


def update_complaint(event: Event) -> Response:
    user = current_user(event)
    old = _load(path_param(event, "id"))
    body = json_body(event)
    validate.expect_version(body, old)
    fields, action = _next_state(body, old, user.username)
    saved = db.save_with_audit(kind=ENTITY, item={**old, **fields}, old=old, actor=user.username, action=action)
    return json_response(HTTPStatus.OK, saved)
