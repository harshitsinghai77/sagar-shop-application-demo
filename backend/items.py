"""Item master (ITEM-1 to ITEM-5). Stored in the items table, keyed by id."""

import difflib
from decimal import Decimal
from http import HTTPStatus
from typing import Any

from boto3.dynamodb.conditions import Attr

from backend import db, validate
from backend.web import ApiError, Event, Response, current_user, json_body, json_response, path_param, require_owner

ENTITY = "ITEM"
# What the UI lists and edits; audit fields (created_*, updated_*) are only read via history.
LIST_FIELDS = ("id", "name", "category", "shelf_life_days", "pack_sizes", "low_stock_threshold",
               "first_alert_pct", "second_alert_days", "active", "merged_into", "merged_into_name", "version",
               "sold_loose", "price_paise", "price_grams", "price_per_kg_paise")
NAME_FIELDS = ("id", "name", "category", "active")
PACK_SIZES = ("250g", "500g", "1kg", "2kg", "5kg", "piece")
FIXED_GRAMS = {"250g": 250, "500g": 500, "1kg": 1000, "2kg": 2000, "5kg": 5000}
MAX_CUSTOM_GRAMS = 50_000  # custom pack weight, 50 kg
LOOSE = "loose"  # pack_size of loose (sold by weight) items: batch, buy and sale quantities are grams
MAX_PACKS = 10_000
MAX_GRAMS = 1_000_000  # per buy or wastage line
MAX_PRICE_PAISE = 10_000_000  # Rs 1,00,000 per pack or per loose price
DEFAULT_PRICE_GRAMS = 1000  # a loose price is for this weight unless price_grams says otherwise
MAX_PRICE_GRAMS = 50_000
SIMILARITY = 0.8


def weight_label(grams: int) -> str:
    """The size label of a pack: '750g', '1.2kg', '2kg'."""
    if grams < 1000:
        return f"{grams}g"
    return f"{format(Decimal(grams) / 1000, 'f')}kg"


def is_loose(item: dict[str, Any]) -> bool:
    return bool(item.get("sold_loose"))


def pack_options(item: dict[str, Any]) -> list[str]:
    """The pack_size values a buy or sale line may use for this item."""
    return [LOOSE] if is_loose(item) else [pack["size"] for pack in item["pack_sizes"]]


def sold_as(item: dict[str, Any]) -> str:
    return "by weight" if is_loose(item) else f"in {', '.join(pack_options(item))}"


def quantity_max(pack_size: str) -> int:
    return MAX_GRAMS if pack_size == LOOSE else MAX_PACKS


def loose_price(item: dict[str, Any]) -> tuple[int, int]:
    """A loose item's price as (paise, grams). Items saved before SELL-8 hold only price_per_kg_paise, which is the price for 1000 g."""
    if item.get("price_paise") is not None:
        return int(item["price_paise"]), int(item.get("price_grams", DEFAULT_PRICE_GRAMS))
    return int(item["price_per_kg_paise"]), DEFAULT_PRICE_GRAMS


def money_for(pack_size: str, quantity: int, unit_price_paise: int, price_grams: int = DEFAULT_PRICE_GRAMS) -> int:
    """Paise for quantity packs at a price per pack, or quantity grams at a price per price_grams (rounded half up)."""
    total = quantity * unit_price_paise
    return (2 * total + price_grams) // (2 * price_grams) if pack_size == LOOSE else total


def quantity_text(quantity: int, pack_size: str) -> str:
    """'3 packs', '750 g' or '3.25 kg' for a quantity in the batch's unit."""
    if pack_size != LOOSE:
        return f"{quantity} {'pack' if quantity == 1 else 'packs'}"
    if quantity < 1000:
        return f"{quantity} g"
    return f"{format(Decimal(quantity) / 1000, 'f')} kg"


def _pack_sizes(body: dict[str, Any]) -> list[dict[str, Any]]:
    raw = body.get("pack_sizes")
    if not isinstance(raw, list) or not raw:
        raise ApiError(HTTPStatus.BAD_REQUEST, "add at least one pack size with a price")
    seen: set[str] = set()
    packs = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise ApiError(HTTPStatus.BAD_REQUEST, "each pack size needs a size and a price")
        if entry.get("weight_g") is not None:
            grams: int | None = validate.integer(entry, "weight_g", minimum=1, maximum=MAX_CUSTOM_GRAMS)
            size = weight_label(grams)
        else:
            size = entry.get("size")
            if size not in PACK_SIZES:
                raise ApiError(HTTPStatus.BAD_REQUEST, f"pack size must be one of {', '.join(PACK_SIZES)}, or a weight_g")
            grams = FIXED_GRAMS.get(size)
        if size in seen:
            raise ApiError(HTTPStatus.BAD_REQUEST, f"pack size {size} is listed twice")
        seen.add(size)
        price = validate.integer(entry, "price_paise", minimum=1, maximum=MAX_PRICE_PAISE)
        packs.append({"size": size, "price_paise": price, **({"weight_g": grams} if grams else {})})
    return sorted(packs, key=lambda p: (p["size"] == "piece", p.get("weight_g", 0)))


def _loose_prices(body: dict[str, Any]) -> dict[str, int]:
    """price_paise per price_grams. price_per_kg_paise is the old input: the same price for 1000 g."""
    if body.get("price_per_kg_paise") is None:
        return {
            "price_paise": validate.integer(body, "price_paise", minimum=1, maximum=MAX_PRICE_PAISE),
            "price_grams": validate.integer(body, "price_grams", minimum=1, maximum=MAX_PRICE_GRAMS, default=DEFAULT_PRICE_GRAMS),
        }
    if body.get("price_paise") is not None or body.get("price_grams") not in (None, DEFAULT_PRICE_GRAMS):
        raise ApiError(HTTPStatus.BAD_REQUEST, "send price_paise with price_grams, or the old price_per_kg_paise, not both")
    return {
        "price_paise": validate.integer(body, "price_per_kg_paise", minimum=1, maximum=MAX_PRICE_PAISE),
        "price_grams": DEFAULT_PRICE_GRAMS,
    }


def _fields(body: dict[str, Any]) -> dict[str, Any]:
    shelf_life = validate.integer(body, "shelf_life_days", minimum=1, maximum=365)
    loose = validate.boolean(body, "sold_loose", default=False)
    fields = {
        "name": validate.text(body, "name", max_len=60),
        "category": validate.text(body, "category", max_len=40),
        "shelf_life_days": shelf_life,
        "low_stock_threshold": validate.integer(body, "low_stock_threshold", minimum=0, maximum=10_000, default=0),
        # EXP-2: first alert at this % of shelf life, second alert this many days before expiry.
        "first_alert_pct": validate.integer(body, "first_alert_pct", minimum=1, maximum=99, default=50),
        "second_alert_days": validate.integer(body, "second_alert_days", minimum=0, maximum=shelf_life, default=min(1, shelf_life)),
        "active": validate.boolean(body, "active", default=True),
        "sold_loose": loose,
    }
    if loose:
        if body.get("pack_sizes") not in (None, []):
            raise ApiError(HTTPStatus.BAD_REQUEST, "a loose item has no pack sizes. Set its price instead.")
        fields.update(_loose_prices(body))
    else:
        if any(body.get(key) is not None for key in ("price_per_kg_paise", "price_paise", "price_grams")):
            raise ApiError(HTTPStatus.BAD_REQUEST, "price_paise and price_grams are only for items sold loose. Packed items set a price per pack size.")
        fields["pack_sizes"] = _pack_sizes(body)
    return fields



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


def _listed(item: dict[str, Any]) -> dict[str, Any]:
    """The list shows a loose price as price_paise and price_grams. price_per_kg_paise stays for the UI, but only when the price is for 1000 g."""
    row = {key: value for key, value in item.items() if key != "price_per_kg_paise"}
    if is_loose(item):
        price, grams = loose_price(item)
        row.update(price_paise=price, price_grams=grams)
        if grams == DEFAULT_PRICE_GRAMS:
            row["price_per_kg_paise"] = price
    return row


def list_items(event: Event) -> Response:
    current_user(event)
    items = sorted((_listed(i) for i in db.scan_all(ENTITY, LIST_FIELDS)), key=lambda i: i["name"].lower())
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
    if fields["sold_loose"] != is_loose(old) and db.scan_all(
        "BATCH", fields=("id",), condition=Attr("item_id").eq(old["id"])
    ):
        # Batches and sales of this item already use packs or grams, so the unit cannot change.
        raise ApiError(HTTPStatus.CONFLICT, "This item already has stock, so it can't switch between packs and loose weight.")
    action = db.update_action(old, fields["active"])
    record = {**old, **fields}
    record.pop("price_per_kg_paise", None)  # replaced by price_paise and price_grams
    saved = db.save_with_audit(kind=ENTITY, item=record, old=old, actor=user.username, action=action)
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
