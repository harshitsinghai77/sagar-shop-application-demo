"""Item master (ITEM-1 to ITEM-5). Stored in the items table, keyed by id."""

import difflib
from http import HTTPStatus
from typing import Any

from backend import db, validate
from backend.web import ApiError, Event, Response, current_user, json_body, json_response, path_param, require_owner

ENTITY = "ITEM"
# What the UI lists and edits; audit fields (created_*, updated_*) are only read via history.
LIST_FIELDS = ("id", "name", "category", "shelf_life_days", "pack_sizes", "low_stock_threshold",
               "first_alert_pct", "second_alert_days", "active", "merged_into", "merged_into_name", "version")
NAME_FIELDS = ("id", "name", "category", "active")
PACK_SIZES = ("250g", "500g", "1kg", "2kg", "5kg", "piece")
MAX_PRICE_PAISE = 10_000_000  # Rs 1,00,000 per pack
SIMILARITY = 0.8


def _pack_sizes(body: dict[str, Any]) -> list[dict[str, Any]]:
    raw = body.get("pack_sizes")
    if not isinstance(raw, list) or not raw:
        raise ApiError(HTTPStatus.BAD_REQUEST, "add at least one pack size with a price")
    seen: set[str] = set()
    packs = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise ApiError(HTTPStatus.BAD_REQUEST, "each pack size needs a size and a price")
        size = entry.get("size")
        if size not in PACK_SIZES:
            raise ApiError(HTTPStatus.BAD_REQUEST, f"pack size must be one of {', '.join(PACK_SIZES)}")
        if size in seen:
            raise ApiError(HTTPStatus.BAD_REQUEST, f"pack size {size} is listed twice")
        seen.add(size)
        packs.append({"size": size, "price_paise": validate.integer(entry, "price_paise", minimum=1, maximum=MAX_PRICE_PAISE)})
    return sorted(packs, key=lambda p: PACK_SIZES.index(p["size"]))


def _fields(body: dict[str, Any]) -> dict[str, Any]:
    shelf_life = validate.integer(body, "shelf_life_days", minimum=1, maximum=365)
    return {
        "name": validate.text(body, "name", max_len=60),
        "category": validate.text(body, "category", max_len=40),
        "shelf_life_days": shelf_life,
        "pack_sizes": _pack_sizes(body),
        "low_stock_threshold": validate.integer(body, "low_stock_threshold", minimum=0, maximum=10_000, default=0),
        # EXP-2: first alert at this % of shelf life, second alert this many days before expiry.
        "first_alert_pct": validate.integer(body, "first_alert_pct", minimum=1, maximum=99, default=50),
        "second_alert_days": validate.integer(body, "second_alert_days", minimum=0, maximum=shelf_life, default=min(1, shelf_life)),
        "active": validate.boolean(body, "active", default=True),
    }


def _check_name(name: str, others: list[dict[str, Any]], confirm_similar: bool) -> None:
    """ITEM-4: block exact duplicates, warn on similar names unless the owner confirms."""
    # shortcut: scan then write can race on concurrent creates, fine with one owner, add a NAME#<normalized> lock item in the transaction if several owners edit at once.
    target = validate.normalize_name(name)
    for other in others:
        if validate.normalize_name(other["name"]) == target:
            raise ApiError(HTTPStatus.CONFLICT, f"{other['name']} already exists", code="duplicate", existing=other)
    if confirm_similar:
        return
    similar = [
        other
        for other in others
        if difflib.SequenceMatcher(None, target, validate.normalize_name(other["name"])).ratio() >= SIMILARITY
    ]
    if similar:
        raise ApiError(HTTPStatus.CONFLICT, "A similar item already exists", code="similar", similar=similar)


def active_item(item_id: str) -> dict[str, Any]:
    """A buyable or sellable item: it exists, is not merged and is active (buys and sales)."""
    item = db.get_item(ENTITY, item_id)
    if item is None:
        raise ApiError(HTTPStatus.BAD_REQUEST, "item not found")
    if item.get("merged_into"):
        raise ApiError(HTTPStatus.BAD_REQUEST, f"{item['name']} was merged into {item['merged_into_name']}. Use that item instead.")
    if not item["active"]:
        raise ApiError(HTTPStatus.BAD_REQUEST, f"{item['name']} is inactive")
    return item


def list_items(event: Event) -> Response:
    current_user(event)
    items = sorted(db.scan_all(ENTITY, LIST_FIELDS), key=lambda i: i["name"].lower())
    return json_response(HTTPStatus.OK, {"items": items, "pack_sizes": PACK_SIZES})


def create_item(event: Event) -> Response:
    user = current_user(event)
    require_owner(user)
    body = json_body(event)
    fields = _fields(body)
    _check_name(fields["name"], db.scan_all(ENTITY, NAME_FIELDS), body.get("confirm_similar") is True)
    item_id = db.new_id()
    saved = db.save_with_audit(
        kind=ENTITY, item={"id": item_id, **fields}, old=None, actor=user.username, action="create"
    )
    return json_response(HTTPStatus.CREATED, saved)


def _load(item_id: str) -> dict[str, Any]:
    item = db.get_item(ENTITY, item_id)
    if item is None:
        raise ApiError(HTTPStatus.NOT_FOUND, "item not found")
    return item


def update_item(event: Event) -> Response:
    user = current_user(event)
    require_owner(user)
    old = _load(path_param(event, "id"))
    body = json_body(event)
    validate.expect_version(body, old)
    if old.get("merged_into"):
        raise ApiError(HTTPStatus.CONFLICT, "This item was merged and can no longer be edited")
    fields = _fields(body)
    if validate.normalize_name(fields["name"]) != validate.normalize_name(old["name"]):
        others = [i for i in db.scan_all(ENTITY, NAME_FIELDS) if i["id"] != old["id"]]
        _check_name(fields["name"], others, body.get("confirm_similar") is True)
    action = db.update_action(old, fields["active"])
    saved = db.save_with_audit(kind=ENTITY, item={**old, **fields}, old=old, actor=user.username, action=action)
    return json_response(HTTPStatus.OK, saved)


def merge_item(event: Event) -> Response:
    """ITEM-5: retire a duplicate. Its history stays; it points at the item that replaces it."""
    user = current_user(event)
    require_owner(user)
    old = _load(path_param(event, "id"))
    body = json_body(event)
    validate.expect_version(body, old)
    target_id = validate.text(body, "into", max_len=64)
    if target_id == old["id"]:
        raise ApiError(HTTPStatus.BAD_REQUEST, "cannot merge an item into itself")
    target = _load(target_id)
    if target.get("merged_into") or not target["active"]:
        raise ApiError(HTTPStatus.BAD_REQUEST, "merge into an active item")
    if old.get("merged_into"):
        raise ApiError(HTTPStatus.CONFLICT, "This item was already merged")
    # Fails with 409 if the target was changed or retired after it was read above.
    target_unchanged = {
        "ConditionCheck": {
            "TableName": db.table(ENTITY).name,
            "Key": {"id": target["id"]},
            "ConditionExpression": "#v = :v AND #a = :yes AND attribute_not_exists(merged_into)",
            "ExpressionAttributeNames": {"#v": "version", "#a": "active"},
            "ExpressionAttributeValues": {":v": target["version"], ":yes": True},
        }
    }
    saved = db.save_with_audit(
        kind=ENTITY,
        item={**old, "active": False, "merged_into": target["id"], "merged_into_name": target["name"]},
        old=old,
        actor=user.username,
        action="merge",
        extra=[target_unchanged],
    )
    return json_response(HTTPStatus.OK, saved)
