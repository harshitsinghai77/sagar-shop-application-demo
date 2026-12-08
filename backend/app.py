"""Lambda entry point for the HTTP API. Requests are routed by HTTP API routeKey."""

import json
import logging
from collections.abc import Callable
from http import HTTPStatus
from typing import Any

logger = logging.getLogger(__name__)

Event = dict[str, Any]
Response = dict[str, Any]
Handler = Callable[[Event], Response]


def json_response(status: HTTPStatus, body: dict[str, Any]) -> Response:
    return {
        "statusCode": status.value,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(body),
    }


def health(event: Event) -> Response:
    return json_response(HTTPStatus.OK, {"status": "ok"})


ROUTES: dict[str, Handler] = {
    "GET /health": health,
}


def lambda_handler(event: Event, context: Any) -> Response:
    route_key = event.get("routeKey", "")
    handler = ROUTES.get(route_key)
    if handler is None:
        logger.info("No route for %s", route_key)
        return json_response(HTTPStatus.NOT_FOUND, {"error": "not found"})
    try:
        logger.info("Handling %s", route_key)
        return handler(event)
    except Exception:
        logger.exception("Unhandled error in %s", route_key)
        return json_response(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "internal error"})
