"""Vendors (VEND-1). Stored in the vendors table, keyed by id."""

from http import HTTPStatus
from typing import Any

from backend import db, validate
from backend.web import ApiError, Event, Response, current_user, json_body, json_response, path_param, require_owner

ENTITY = "VENDOR"
LIST_FIELDS = ("id", "name", "phone", "is_main", "notes", "active", "version")
NAME_FIELDS = ("id", "name")


def _fields(body: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": validate.text(body, "name", max_len=60),
        "phone": validate.phone(body, "phone"),
        "is_main": validate.boolean(body, "is_main", default=False),
        "notes": validate.text(body, "notes", required=False, max_len=300),
        "active": validate.boolean(body, "active", default=True),
    }


def _check_unique(name: str, others: list[dict[str, Any]]) -> None:
    key = "".join(name.lower().split())
    for other in others:
        if "".join(other["name"].lower().split()) == key:
            raise ApiError(HTTPStatus.CONFLICT, f"{other['name']} already exists", code="duplicate")


def list_vendors(event: Event) -> Response:
    current_user(event)
    vendors = sorted(db.scan_all(ENTITY, LIST_FIELDS), key=lambda v: (not v["is_main"], v["name"].lower()))
    return json_response(HTTPStatus.OK, {"vendors": vendors})


def create_vendor(event: Event) -> Response:
    user = current_user(event)
    require_owner(user)
    fields = _fields(json_body(event))
    _check_unique(fields["name"], db.scan_all(ENTITY, NAME_FIELDS))
    vendor_id = db.new_id()
    saved = db.save_with_audit(
        kind=ENTITY, item={"id": vendor_id, **fields}, old=None, actor=user.username, action="create"
    )
    return json_response(HTTPStatus.CREATED, saved)


def update_vendor(event: Event) -> Response:
    user = current_user(event)
    require_owner(user)
    old = db.get_item(ENTITY, path_param(event, "id"))
    if old is None:
        raise ApiError(HTTPStatus.NOT_FOUND, "vendor not found")
    body = json_body(event)
    if validate.integer(body, "version", minimum=1, maximum=10**9) != int(old["version"]):
        raise ApiError(HTTPStatus.CONFLICT, "This entry was changed by someone else. Reload and try again.")
    fields = _fields(body)
    if fields["name"].lower() != old["name"].lower():
        _check_unique(fields["name"], [v for v in db.scan_all(ENTITY, NAME_FIELDS) if v["id"] != old["id"]])
    action = "deactivate" if old["active"] and not fields["active"] else "update"
    saved = db.save_with_audit(kind=ENTITY, item={**old, **fields}, old=old, actor=user.username, action=action)
    return json_response(HTTPStatus.OK, saved)
