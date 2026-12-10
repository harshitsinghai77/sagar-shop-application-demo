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
    # shortcut: scan then write can race on concurrent creates, fine with one owner, add a NAME#<normalized> lock item in the transaction if several owners edit at once.
    key = validate.normalize_name(name)
    for other in others:
        if validate.normalize_name(other["name"]) == key:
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
    validate.expect_version(body, old)
    fields = _fields(body)
    if validate.normalize_name(fields["name"]) != validate.normalize_name(old["name"]):
        _check_unique(fields["name"], [v for v in db.scan_all(ENTITY, NAME_FIELDS) if v["id"] != old["id"]])
    action = db.update_action(old, fields["active"])
    saved = db.save_with_audit(kind=ENTITY, item={**old, **fields}, old=old, actor=user.username, action=action)
    return json_response(HTTPStatus.OK, saved)
