"""Request and response helpers for HTTP API (payload format 2.0) events."""

import json
import logging
from dataclasses import dataclass
from decimal import Decimal
from http import HTTPStatus
from typing import Any

logger = logging.getLogger(__name__)

Event = dict[str, Any]
Response = dict[str, Any]

OWNER = "owner"
STAFF = "staff"
CONFLICT_MESSAGE = "This entry was changed by someone else. Reload and try again."
MAX_PATH_PARAM_LENGTH = 64  # Ids are uuid4 hex (32 chars); longer values are not ids.


class ApiError(Exception):
    def __init__(self, status: HTTPStatus, message: str, **details: Any) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.details = details


@dataclass(frozen=True)
class User:
    username: str
    groups: frozenset[str]

    @property
    def is_owner(self) -> bool:
        return OWNER in self.groups


def _json_default(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, set):
        return sorted(value)
    raise TypeError(f"Cannot serialize {type(value).__name__}")


def json_response(status: HTTPStatus, body: Any) -> Response:
    return {
        "statusCode": status.value,
        "headers": {"content-type": "application/json", "cache-control": "no-store"},
        "body": json.dumps(body, default=_json_default),
    }


def parse_groups(raw: Any) -> frozenset[str]:
    # HTTP API flattens list claims to a string like "[owner staff]"; the local server passes a real list.
    if isinstance(raw, list):
        return frozenset(str(group) for group in raw)
    if isinstance(raw, str):
        return frozenset(raw.strip("[]").replace(",", " ").split())
    return frozenset()


def current_user(event: Event) -> User:
    claims = event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims") or {}
    username = claims.get("username") or claims.get("cognito:username")
    if not username:
        raise ApiError(HTTPStatus.UNAUTHORIZED, "not signed in")
    return User(username=str(username), groups=parse_groups(claims.get("cognito:groups")))


def require_owner(user: User) -> None:
    if not user.is_owner:
        raise ApiError(HTTPStatus.FORBIDDEN, "owner only")


def json_body(event: Event) -> dict[str, Any]:
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        raise ApiError(HTTPStatus.BAD_REQUEST, "body must be JSON text")
    try:
        body = json.loads(raw, parse_float=Decimal) if raw else {}
    except ValueError:  # JSONDecodeError, or an integer over Python's digit limit
        raise ApiError(HTTPStatus.BAD_REQUEST, "body is not valid JSON") from None
    if not isinstance(body, dict):
        raise ApiError(HTTPStatus.BAD_REQUEST, "body must be a JSON object")
    return body


def path_param(event: Event, name: str) -> str:
    value = (event.get("pathParameters") or {}).get(name)
    if not value:
        raise ApiError(HTTPStatus.BAD_REQUEST, f"missing path parameter {name}")
    if len(value) > MAX_PATH_PARAM_LENGTH:
        raise ApiError(HTTPStatus.BAD_REQUEST, f"{name} is not a valid id")
    return value
