"""Input validation at the Lambda boundary. Each helper raises ApiError(400) with a readable message."""

import re
from datetime import date
from decimal import Decimal
from http import HTTPStatus
from typing import Any

from backend.web import CONFLICT_MESSAGE, ApiError


def _bad(message: str) -> ApiError:
    return ApiError(HTTPStatus.BAD_REQUEST, message)


def text(body: dict[str, Any], key: str, *, required: bool = True, max_len: int = 100) -> str:
    value = body.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise _bad(f"{key} is required")
        return ""
    if not isinstance(value, str):
        raise _bad(f"{key} must be text")
    value = " ".join(value.split())
    if len(value) > max_len:
        raise _bad(f"{key} must be at most {max_len} characters")
    return value


def integer(body: dict[str, Any], key: str, *, minimum: int, maximum: int, default: int | None = None) -> int:
    value = body.get(key, default)
    if value is None:
        raise _bad(f"{key} is required")
    if isinstance(value, bool) or not isinstance(value, (int, Decimal)):
        raise _bad(f"{key} must be a whole number")
    # Check Decimals before int(): int() of 1e999999999 would build a huge integer.
    if isinstance(value, Decimal) and (not value.is_finite() or value != value.to_integral_value()):
        raise _bad(f"{key} must be a whole number")
    if not minimum <= value <= maximum:
        raise _bad(f"{key} must be between {minimum} and {maximum}")
    return int(value)


def expect_version(body: dict[str, Any], old: dict[str, Any]) -> None:
    """Optimistic lock: the client must send the version it read, or the save is refused (409)."""
    if integer(body, "version", minimum=1, maximum=10**9) != int(old["version"]):
        raise ApiError(HTTPStatus.CONFLICT, CONFLICT_MESSAGE)


def normalize_name(name: str) -> str:
    """Duplicate-check key: case and spaces ignored."""
    return "".join(name.lower().split())


def boolean(body: dict[str, Any], key: str, *, default: bool) -> bool:
    value = body.get(key, default)
    if not isinstance(value, bool):
        raise _bad(f"{key} must be true or false")
    return value


def choice(body: dict[str, Any], key: str, options: tuple[str, ...]) -> str:
    value = body.get(key)
    if value not in options:
        raise _bad(f"{key} must be one of {', '.join(options)}")
    return value


DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def iso_date(body: dict[str, Any], key: str, *, required: bool = True) -> str | None:
    """A calendar date as YYYY-MM-DD. Missing, null or empty is None unless required."""
    value = body.get(key)
    if value is None or value == "":
        if required:
            raise _bad(f"{key} is required")
        return None
    if not isinstance(value, str) or not DATE.fullmatch(value):
        raise _bad(f"{key} must be a date like 2026-12-19")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise _bad(f"{key} must be a real date") from None


PHONE = re.compile(r"^\+?[0-9 ]{7,15}$")


def phone(body: dict[str, Any], key: str) -> str:
    value = text(body, key, required=False, max_len=20)
    if value and not PHONE.match(value):
        raise _bad(f"{key} must be a phone number")
    return value
