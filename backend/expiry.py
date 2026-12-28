"""Expiry alerts and discount marks on batches (EXP-1 to EXP-5, AUD-1). Spec: docs/m5-expiry-complaints.md."""

from datetime import date
from http import HTTPStatus
from typing import Any

from boto3.dynamodb.conditions import Attr

from backend import db, items, purchases
from backend.web import ApiError, Event, Response, current_user, json_body, json_response, path_param

LEVELS = ("expired", "final", "first")  # most urgent first


def today() -> str:
    return db.ist_date(db.now_iso())


def is_sellable(expiry_date: str, day: str) -> bool:
    """EXP-5: a batch is sellable through its expiry date (IST) and not after it."""
    return expiry_date >= day


def _left_fields(batch: dict[str, Any]) -> dict[str, Any]:
    """Loose batches report grams under grams_left with unit g. Packed batches keep packs_left."""
    if batch["pack_size"] == items.LOOSE:
        return {"unit": "g", "grams_left": int(batch["quantity_left"])}
    return {"packs_left": int(batch["quantity_left"])}


def _level(batch: dict[str, Any], item: dict[str, Any], day: str) -> tuple[str | None, int]:
    """The alert level of an open batch (None when no alert) and the days until its expiry date."""
    today_date = date.fromisoformat(day)
    days_left = (date.fromisoformat(batch["expiry_date"]) - today_date).days
    if days_left < 0:
        return "expired", days_left
    if days_left <= int(item["second_alert_days"]):
        return "final", days_left
    age = (today_date - date.fromisoformat(db.ist_date(batch["arrived_at"]))).days
    first_at = max(1, (int(item["shelf_life_days"]) * int(item["first_alert_pct"]) + 50) // 100)
    return ("first" if age >= first_at else None), days_left


def expiry_alerts(event: Event) -> Response:
    current_user(event)
    day = today()
    rules = {
        item["id"]: item
        for item in db.scan_all(
            items.ENTITY, fields=("id", "name", "shelf_life_days", "first_alert_pct", "second_alert_days")
        )
    }
    # shortcut: full scan of batches for every page load, fine for a few thousand batches, add an expiry-keyed index when it grows.
    condition = Attr("deleted").eq(False) & Attr("quantity_left").gt(0)
    alerts = []
    for batch in db.scan_all(purchases.BATCH, condition=condition):
        item = rules[batch["item_id"]]
        level, days_left = _level(batch, item, day)
        if level is None:
            continue
        alerts.append(
            {
                "batch_id": batch["id"],
                "item_id": batch["item_id"],
                "item_name": item["name"],
                "pack_size": batch["pack_size"],
                "vendor_name": batch["vendor_name"],
                "arrived_at": batch["arrived_at"],
                "expiry_date": batch["expiry_date"],
                **_left_fields(batch),
                "level": level,
                "days_left": days_left,
                "discount_marked": bool(batch.get("discount_marked", False)),
            }
        )
    alerts.sort(key=lambda a: (LEVELS.index(a["level"]), a["expiry_date"], a["arrived_at"]))
    counts = {level: sum(a["level"] == level for a in alerts) for level in LEVELS}
    return json_response(HTTPStatus.OK, {"alerts": alerts, "counts": counts})


def set_discount(event: Event) -> Response:
    """EXP-4: a hint for the counter. Prices are still set per sale. Writes an Update, never a Put (see db.update_with_audit)."""
    user = current_user(event)
    body = json_body(event)
    marked = body.get("discount_marked")
    if not isinstance(marked, bool):
        raise ApiError(HTTPStatus.BAD_REQUEST, "discount_marked must be true or false")
    batch = db.get_item(purchases.BATCH, path_param(event, "id"))
    if batch is None or batch["deleted"]:
        raise ApiError(HTTPStatus.NOT_FOUND, "batch not found")
    action = "mark_discount" if marked else "clear_discount"
    saved = db.update_with_audit(
        kind=purchases.BATCH, old=batch, changes={"discount_marked": marked}, actor=user.username, action=action
    )
    return json_response(HTTPStatus.OK, purchases.for_user(user, saved))
