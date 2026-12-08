"""DynamoDB access. One table, pk/sk only.

Every write goes through save_with_audit, which writes the entity and its audit record
in one transaction (AUD-1), so a change can never exist without its history.
"""

import logging
import os
import uuid
from datetime import UTC, datetime, timedelta, timezone
from http import HTTPStatus
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from backend.web import ApiError

logger = logging.getLogger(__name__)

_table = None


def table() -> Any:
    global _table
    if _table is None:
        _table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
    return _table


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def new_id() -> str:
    return uuid.uuid4().hex


def query_partition(pk: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    kwargs: dict[str, Any] = {"KeyConditionExpression": Key("pk").eq(pk)}
    while True:
        page = table().query(**kwargs)
        items.extend(page["Items"])
        if "LastEvaluatedKey" not in page:
            return items
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def get_item(pk: str, sk: str) -> dict[str, Any] | None:
    return table().get_item(Key={"pk": pk, "sk": sk}, ConsistentRead=True).get("Item")


def audit_key(entity_type: str, entity_id: str) -> str:
    return f"AUDIT#{entity_type}#{entity_id}"


IST = timezone(timedelta(hours=5, minutes=30))  # India has no DST, so a fixed offset is exact.


def ist_date(iso_utc: str) -> str:
    return datetime.fromisoformat(iso_utc).astimezone(IST).date().isoformat()


def audit_day_key(iso_utc: str) -> str:
    return f"AUDITLOG#{ist_date(iso_utc)}"


def audit_log(day: str) -> list[dict[str, Any]]:
    records = query_partition(f"AUDITLOG#{day}")
    return [_public(record) for record in sorted(records, key=lambda r: r["sk"], reverse=True)]


def _public(item: dict[str, Any] | None) -> dict[str, Any] | None:
    if item is None:
        return None
    return {key: value for key, value in item.items() if key not in ("pk", "sk")}


def save_with_audit(
    *,
    entity_type: str,
    item: dict[str, Any],
    old: dict[str, Any] | None,
    actor: str,
    action: str,
) -> dict[str, Any]:
    """Write item (create when old is None, else update guarded by version) plus an audit record."""
    at = now_iso()
    version = int(old["version"]) + 1 if old else 1
    item = {**item, "version": version, "updated_at": at, "updated_by": actor}
    if old is None:
        item |= {"created_at": at, "created_by": actor}
        condition: dict[str, Any] = {"ConditionExpression": "attribute_not_exists(pk)"}
    else:
        item |= {"created_at": old["created_at"], "created_by": old["created_by"]}
        condition = {
            "ConditionExpression": "#v = :expected",
            "ExpressionAttributeNames": {"#v": "version"},
            "ExpressionAttributeValues": {":expected": old["version"]},
        }
    audit = {
        "pk": audit_key(entity_type, item["id"]),
        "sk": f"{at}#{new_id()}",
        "entity_type": entity_type,
        "entity_id": item["id"],
        "action": action,
        "actor": actor,
        "at": at,
        "old": _public(old),
        "new": _public(item),
    }
    # Same record again in the day partition, for the global audit view without a GSI.
    daily_audit = {**audit, "pk": audit_day_key(at)}
    name = table().name
    try:
        # The resource's client serializes native Python values for us.
        table().meta.client.transact_write_items(
            TransactItems=[
                {"Put": {"TableName": name, "Item": item, **condition}},
                {"Put": {"TableName": name, "Item": audit, "ConditionExpression": "attribute_not_exists(pk)"}},
                {"Put": {"TableName": name, "Item": daily_audit, "ConditionExpression": "attribute_not_exists(pk)"}},
            ]
        )
    except ClientError as error:
        if error.response["Error"]["Code"] == "TransactionCanceledException":
            logger.info("Write conflict on %s %s", entity_type, item["id"])
            raise ApiError(HTTPStatus.CONFLICT, "This entry was changed by someone else. Reload and try again.") from None
        raise
    logger.info("%s %s %s by %s", action, entity_type, item["id"], actor)
    return _public(item)


def history(entity_type: str, entity_id: str) -> list[dict[str, Any]]:
    records = query_partition(audit_key(entity_type, entity_id))
    return [_public(record) for record in sorted(records, key=lambda r: r["sk"], reverse=True)]


def public(item: dict[str, Any]) -> dict[str, Any]:
    return _public(item)
