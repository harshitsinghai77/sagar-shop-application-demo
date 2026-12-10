"""Lambda entry point for the HTTP API. Requests are routed by HTTP API routeKey."""

import logging
from collections.abc import Callable
from datetime import date
from http import HTTPStatus
from typing import Any

from backend import complaints, db, expiry, items, purchases, reports, sales, vendors, wastage
from backend.web import ApiError, Event, Response, User, current_user, json_response, path_param

logging.getLogger().setLevel(logging.INFO)
logger = logging.getLogger(__name__)

Handler = Callable[[Event], Response]
AUDITED_ENTITIES = {
    "item": items.ENTITY,
    "vendor": vendors.ENTITY,
    "purchase": purchases.ENTITY,
    "batch": purchases.BATCH,
    "sale": sales.ENTITY,
    "waste": wastage.ENTITY,
    "complaint": complaints.ENTITY,
}


def health(event: Event) -> Response:
    return json_response(HTTPStatus.OK, {"status": "ok"})


def me(event: Event) -> Response:
    user = current_user(event)
    return json_response(
        HTTPStatus.OK,
        {"username": user.username, "groups": sorted(user.groups), "role": "owner" if user.is_owner else "staff"},
    )


def _for_user(user: User, records: list[dict]) -> list[dict]:
    """Buy, batch and wastage audit records hold cost fields in old and new, so staff get them with costs removed."""
    return [
        purchases.for_user(user, r)
        if r["entity_type"] in (purchases.ENTITY, purchases.BATCH, wastage.ENTITY)
        else r
        for r in records
    ]


def entity_history(event: Event) -> Response:
    """AUD-3: history of one entry. Owner and staff can read it."""
    user = current_user(event)
    entity_type = AUDITED_ENTITIES.get(path_param(event, "kind"))
    if entity_type is None:
        raise ApiError(HTTPStatus.NOT_FOUND, "unknown entry type")
    records = db.history(entity_type, path_param(event, "id"))
    return json_response(HTTPStatus.OK, {"history": _for_user(user, records)})


def audit_log(event: Event) -> Response:
    """AUD-3: global audit view, one IST day at a time. Owner and staff can read it."""
    user = current_user(event)
    day = (event.get("queryStringParameters") or {}).get("date") or db.ist_date(db.now_iso())
    try:
        day = date.fromisoformat(day).isoformat()
    except ValueError:
        raise ApiError(HTTPStatus.BAD_REQUEST, "date must be YYYY-MM-DD") from None
    return json_response(HTTPStatus.OK, {"date": day, "records": _for_user(user, db.audit_log(day))})


ROUTES: dict[str, Handler] = {
    "GET /api/health": health,
    "GET /api/me": me,
    "GET /api/items": items.list_items,
    "POST /api/items": items.create_item,
    "PUT /api/items/{id}": items.update_item,
    "POST /api/items/{id}/merge": items.merge_item,
    "GET /api/vendors": vendors.list_vendors,
    "POST /api/vendors": vendors.create_vendor,
    "PUT /api/vendors/{id}": vendors.update_vendor,
    "POST /api/purchases": purchases.create_purchase,
    "GET /api/purchases": purchases.list_purchases,
    "GET /api/purchases/{id}": purchases.get_purchase,
    "PUT /api/purchases/{id}": purchases.update_purchase,
    "DELETE /api/purchases/{id}": purchases.delete_purchase,
    "GET /api/batches": purchases.list_batches,
    "GET /api/history/{kind}/{id}": entity_history,
    "GET /api/audit": audit_log,
    "POST /api/sales": sales.create_sale,
    "GET /api/sales": sales.list_sales,
    "GET /api/sales/{id}": sales.get_sale,
    "DELETE /api/sales/{id}": sales.void_sale,
    "GET /api/stock": sales.stock,
    "POST /api/wastage": wastage.create_wastage,
    "GET /api/wastage": wastage.list_wastage,
    "GET /api/wastage/{id}": wastage.get_wastage,
    "DELETE /api/wastage/{id}": wastage.void_wastage,
    "GET /api/expiry": expiry.expiry_alerts,
    "PUT /api/batches/{id}/discount": expiry.set_discount,
    # Declared before /api/complaints/{id} so the router matches "batches" as a literal path.
    "GET /api/complaints/batches": complaints.complaint_batches,
    "POST /api/complaints": complaints.create_complaint,
    "GET /api/complaints": complaints.list_complaints,
    "GET /api/complaints/{id}": complaints.get_complaint,
    "PUT /api/complaints/{id}": complaints.update_complaint,
    "GET /api/reports": reports.get_report,
}


def lambda_handler(event: Event, context: Any) -> Response:
    route_key = event.get("routeKey", "")
    handler = ROUTES.get(route_key)
    if handler is None:
        logger.info("No route for %s", route_key)
        return json_response(HTTPStatus.NOT_FOUND, {"error": "not found"})
    try:
        return handler(event)
    except ApiError as error:
        logger.info("%s -> %s %s", route_key, error.status.value, error.message)
        return json_response(error.status, {"error": error.message, **error.details})
    except Exception:
        logger.exception("Unhandled error in %s", route_key)
        return json_response(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "internal error"})
