"""DynamoDB access. One table per entity type plus an append-only audit table.

Every write goes through save_with_audit, which writes the entity and its audit records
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
from botocore.config import Config
from botocore.exceptions import ClientError

from backend.web import CONFLICT_MESSAGE, ApiError

logger = logging.getLogger(__name__)

# Short timeouts: botocore's defaults (60 s read, 5 attempts) let one stalled call hang for minutes.
# The Lambda timeout is 10 s, so the client gives up inside that budget and the request gets a clean error.
DYNAMO_CONFIG = Config(connect_timeout=2, read_timeout=4, retries={"max_attempts": 2, "mode": "standard"})
TABLE_ENV = {
    "ITEM": "ITEMS_TABLE",
    "VENDOR": "VENDORS_TABLE",
    "PURCHASE": "PURCHASES_TABLE",
    "BATCH": "BATCHES_TABLE",
    "SALE": "SALES_TABLE",
    "WASTE": "WASTE_TABLE",
    "AUDIT": "AUDIT_TABLE",
    "COMPLAINT": "COMPLAINTS_TABLE",
}
IST = timezone(timedelta(hours=5, minutes=30))  # India has no DST, so a fixed offset is exact.

_resource = None


def _dynamodb() -> Any:
    global _resource
    if _resource is None:
        _resource = boto3.resource("dynamodb", config=DYNAMO_CONFIG)
    return _resource


def table(kind: str) -> Any:
    return _dynamodb().Table(os.environ[TABLE_ENV[kind]])


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def new_id() -> str:
    return uuid.uuid4().hex


def ist_date(iso_utc: str) -> str:
    return datetime.fromisoformat(iso_utc).astimezone(IST).date().isoformat()


def scan_all(kind: str, fields: tuple[str, ...] | None = None, condition: Any | None = None) -> list[dict[str, Any]]:
    """All rows of a table. fields limits the attributes returned (ProjectionExpression).
    condition is a boto3 filter applied after the read (FilterExpression).

    Projection shrinks the response only; DynamoDB still bills the scan by full item size.
    """
    # shortcut: full scan, fine for a few hundred items or vendors, switch to a keyed query if a table grows past a few thousand rows.
    items: list[dict[str, Any]] = []
    kwargs: dict[str, Any] = {}
    if fields:
        names = {f"#f{i}": field for i, field in enumerate(fields)}
        kwargs |= {"ProjectionExpression": ", ".join(names), "ExpressionAttributeNames": names}
    if condition is not None:
        kwargs["FilterExpression"] = condition
    while True:
        page = table(kind).scan(**kwargs)
        items.extend(page["Items"])
        if "LastEvaluatedKey" not in page:
            return items
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def get_item(kind: str, entity_id: str) -> dict[str, Any] | None:
    return table(kind).get_item(Key={"id": entity_id}, ConsistentRead=True).get("Item")


def _query_audit(pk: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    kwargs: dict[str, Any] = {"KeyConditionExpression": Key("pk").eq(pk), "ScanIndexForward": False}
    while True:
        page = table("AUDIT").query(**kwargs)
        records.extend(page["Items"])
        if "LastEvaluatedKey" not in page:
            return [_strip_keys(record) for record in records]
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def _strip_keys(record: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in record.items() if key != "pk"}


def save_with_audit(
    *,
    kind: str,
    item: dict[str, Any],
    old: dict[str, Any] | None,
    actor: str,
    action: str,
    extra: list[dict[str, Any]] | None = None,
    extra_conflict: str | None = None,
) -> dict[str, Any]:
    """Write item (create when old is None, else update guarded by version) plus its audit records.

    extra adds more low-level TransactItems to the same transaction (e.g. a stock change or a
    ConditionCheck). DynamoDB allows at most 100 items per transaction; this uses 3 plus extra.
    extra_conflict replaces the generic 409 message when an extra item's condition fails.
    """
    at = now_iso()
    item = {**item, "version": int(old["version"]) + 1 if old else 1, "updated_at": at, "updated_by": actor}
    if old is None:
        item |= {"created_at": at, "created_by": actor}
        condition: dict[str, Any] = {"ConditionExpression": "attribute_not_exists(id)"}
    else:
        item |= {"created_at": old["created_at"], "created_by": old["created_by"]}
        condition = {
            "ConditionExpression": "#v = :expected",
            "ExpressionAttributeNames": {"#v": "version"},
            "ExpressionAttributeValues": {":expected": old["version"]},
        }
    entity_put = {"Put": {"TableName": table(kind).name, "Item": item, **condition}}
    _commit(kind, item, at, action, actor, old, entity_put, extra, extra_conflict)
    return item


def update_with_audit(
    *, kind: str, old: dict[str, Any], changes: dict[str, Any], actor: str, action: str
) -> dict[str, Any]:
    """Set some fields of an entity in place, plus its audit records, in one transaction.

    Unlike save_with_audit this is an Update, not a Put, so a stale copy read earlier can't undo
    fields other writers changed since (e.g. quantity_left). Fails if the entity was deleted.
    """
    at = now_iso()
    item = {**old, **changes, "version": int(old["version"]) + 1}
    names = {f"#f{i}": field for i, field in enumerate(changes)} | {"#ver": "version", "#del": "deleted"}
    values = {f":f{i}": value for i, value in enumerate(changes.values())} | {":one": 1, ":no": False}
    set_parts = [f"#f{i} = :f{i}" for i in range(len(changes))]
    entity_update = {
        "Update": {
            "TableName": table(kind).name,
            "Key": {"id": old["id"]},
            "UpdateExpression": "SET " + ", ".join(set_parts) + ", #ver = #ver + :one",
            "ConditionExpression": "#del = :no",
            "ExpressionAttributeNames": names,
            "ExpressionAttributeValues": values,
        }
    }
    # quantity_left is left out of the audit: a sale may have changed it after our read.
    audit_new = {k: v for k, v in item.items() if k != "quantity_left"}
    audit_old = {k: v for k, v in old.items() if k != "quantity_left"}
    _commit(kind, audit_new, at, action, actor, audit_old, entity_update, None, None)
    return item


def _commit(
    kind: str,
    item: dict[str, Any],
    at: str,
    action: str,
    actor: str,
    old: dict[str, Any] | None,
    entity_op: dict[str, Any],
    extra: list[dict[str, Any]] | None,
    extra_conflict: str | None,
) -> None:
    """Run the entity write, two audit Puts and extra items as one TransactWriteItems call."""
    record = {
        "sk": f"{at}#{new_id()}",
        "entity_type": kind,
        "entity_id": item["id"],
        "action": action,
        "actor": actor,
        "at": at,
        "old": old,
        "new": item,
    }
    audit_table = table("AUDIT").name
    new_only = {"ConditionExpression": "attribute_not_exists(pk)"}
    # One token per save: a botocore retry after a lost response replays the success, not a 409 (AUD-1).
    token = new_id()
    try:
        # The resource's client serializes native Python values for us.
        _dynamodb().meta.client.transact_write_items(
            TransactItems=[
                entity_op,
                {"Put": {"TableName": audit_table, "Item": {"pk": f"{kind}#{item['id']}", **record}, **new_only}},
                {"Put": {"TableName": audit_table, "Item": {"pk": f"DAY#{ist_date(at)}", **record}, **new_only}},
                *(extra or []),
            ],
            ClientRequestToken=token,
        )
    except ClientError as error:
        if error.response["Error"]["Code"] != "TransactionCanceledException":
            raise
        codes = [reason.get("Code") for reason in error.response.get("CancellationReasons", [])]
        conflicts = {"ConditionalCheckFailed", "TransactionConflict"}
        # Cancellation reasons follow TransactItems order: entity, two audit records, then extra.
        if extra_conflict and set(codes[3:]) & conflicts and not set(codes[:1]) & conflicts:
            logger.info("Extra condition failed on %s %s", kind, item["id"])
            raise ApiError(HTTPStatus.CONFLICT, extra_conflict) from None
        if set(codes) & conflicts:
            logger.info("Write conflict on %s %s", kind, item["id"])
            raise ApiError(HTTPStatus.CONFLICT, CONFLICT_MESSAGE) from None
        logger.exception("Transaction cancelled on %s %s: %s", kind, item["id"], sorted(map(str, codes)))
        raise
    logger.info("%s %s %s by %s", action, kind, item["id"], actor)


def update_action(old: dict[str, Any], active: bool) -> str:
    """Audit action for an edit. Going inactive or active is logged apart from a plain update."""
    if old["active"] == active:
        return "update"
    return "activate" if active else "deactivate"


def history(kind: str, entity_id: str) -> list[dict[str, Any]]:
    return _query_audit(f"{kind}#{entity_id}")


def audit_log(day: str) -> list[dict[str, Any]]:
    return _query_audit(f"DAY#{day}")
