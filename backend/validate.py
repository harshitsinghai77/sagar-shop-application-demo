"""Input validation at the Lambda boundary. Each helper raises ApiError(400) with a readable message."""

import re
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from http import HTTPStatus
from typing import Any

from backend import db
from backend.web import CONFLICT_MESSAGE, ApiError

MAX_FUTURE = timedelta(minutes=10)
MAX_RANGE_DAYS = 366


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


def _utc_text(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def moment(body: dict[str, Any], key: str, *, max_past: timedelta) -> str:
    """A date and time with a time zone, stored as UTC ISO text. Missing means now (BUY-5, SELL-6)."""
    now = datetime.now(UTC)
    raw = body.get(key)
    if raw in (None, ""):
        return _utc_text(now)
    if not isinstance(raw, str):
        raise _bad(f"{key} must be a date and time as text")
    try:
        value = datetime.fromisoformat(raw)
    except ValueError:
        raise _bad(f"{key} must look like 2026-12-09T09:00:00+05:30") from None
    if value.tzinfo is None:
        raise _bad(f"{key} needs a time zone, for example ...Z or ...+05:30")
    value = value.astimezone(UTC)
    if value > now + MAX_FUTURE:
        raise _bad(f"{key} can't be more than 10 minutes in the future")
    if value < now - max_past:
        raise _bad(f"{key} can't be more than {max_past.days} days in the past")
    return _utc_text(value)


def flag(query: dict[str, str], key: str) -> bool:
    raw = query.get(key, "false")
    if raw not in ("true", "false"):
        raise _bad(f"{key} must be true or false")
    return raw == "true"


def query_version(query: dict[str, str]) -> int:
    """The version a delete must name, sent as ?version=N."""
    raw = query.get("version", "")
    if not (raw.isascii() and raw.isdigit() and len(raw) <= 9):
        raise _bad("version is required, sent as ?version=N")
    return int(raw)


def date_range(query: dict[str, str], *, default_days: int) -> tuple[str, str]:
    """IST dates, both ends inclusive. Without 'from', the range is default_days ending at 'to' (today if omitted)."""
    end = iso_date(query, "to", required=False) or db.ist_date(db.now_iso())
    start = iso_date(query, "from", required=False)
    if start is None:
        start = (date.fromisoformat(end) - timedelta(days=default_days - 1)).isoformat()
    if start > end:
        raise _bad("from must be on or before to")
    if (date.fromisoformat(end) - date.fromisoformat(start)).days + 1 > MAX_RANGE_DAYS:
        raise _bad(f"the date range can be at most {MAX_RANGE_DAYS} days")
    return start, end
