"""Lambda entry point for the HTTP API. Requests are routed by HTTP API routeKey."""

import logging
from collections.abc import Callable
from http import HTTPStatus
from typing import Any

from backend.web import ApiError, Event, Response, current_user, json_response

logging.getLogger().setLevel(logging.INFO)
logger = logging.getLogger(__name__)

Handler = Callable[[Event], Response]


def health(event: Event) -> Response:
    return json_response(HTTPStatus.OK, {"status": "ok"})


def me(event: Event) -> Response:
    user = current_user(event)
    return json_response(
        HTTPStatus.OK,
        {"username": user.username, "groups": sorted(user.groups), "role": "owner" if user.is_owner else "staff"},
    )


ROUTES: dict[str, Handler] = {
    "GET /api/health": health,
    "GET /api/me": me,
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
