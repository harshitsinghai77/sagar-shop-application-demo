"""Throwaway check for the M1 review fixes against the real tables.
python -m scripts.check_review_fixes   (cleans up everything it creates)
"""

import json
import time
import uuid

import scripts.local_server  # noqa: F401  sets the boto3 profile session and TABLE_NAME
from backend import db, items
from backend.app import lambda_handler

RUN = uuid.uuid4().hex[:6]
created: list[tuple[str, str]] = []


def call(route: str, *, params=None, body=None, raw=None):
    payload = raw if raw is not None else (json.dumps(body) if body is not None else None)
    event = {
        "routeKey": route,
        "pathParameters": params,
        "queryStringParameters": None,
        "body": payload,
        "requestContext": {"authorizer": {"jwt": {"claims": {"username": "check-owner", "cognito:groups": "[owner]"}}}},
    }
    result = lambda_handler(event, None)
    return result["statusCode"], json.loads(result["body"])


def item_body(name, **extra):
    return {
        "name": name,
        "category": "Check",
        "shelf_life_days": 10,
        "pack_sizes": [{"size": "500g", "price_paise": 45000}],
        "confirm_similar": True,
        **extra,
    }


def create(name):
    status, item = call("POST /api/items", body=item_body(name))
    assert status == 201, item
    created.append(("ITEM", item["id"]))
    return item


try:
    # (a) 1e999999999 is valid JSON but must not turn into a huge integer.
    raw = '{"name": "x", "category": "y", "shelf_life_days": 1e999999999, "pack_sizes": [{"size": "500g", "price_paise": 1}]}'
    started = time.monotonic()
    status, body = call("POST /api/items", raw=raw)
    assert status == 400 and "between" in body["error"], body
    assert time.monotonic() - started < 2
    # An integer past Python's digit limit is a 400, not a 500.
    status, body = call("POST /api/items", raw='{"shelf_life_days": ' + "9" * 5000 + "}")
    assert status == 400 and body["error"] == "body is not valid JSON", body

    # (b) A 100-character id is rejected before any table read.
    status, body = call("PUT /api/items/{id}", params={"id": "a" * 100}, body={"version": 1})
    assert status == 400, body
    status, body = call("GET /api/history/{kind}/{id}", params={"kind": "item", "id": "a" * 100})
    assert status == 400, body

    # (c) The target changes after the merge reads it: the transaction must refuse the merge.
    target = create(f"Ladoo {RUN}")
    source = create(f"Barfi {RUN}")
    stale_target = db.get_item("ITEM", target["id"])
    status, bumped = call(
        "PUT /api/items/{id}", params={"id": target["id"]}, body=item_body(f"Ladoo {RUN}", version=1, low_stock_threshold=3)
    )
    assert status == 200 and bumped["version"] == 2, bumped
    original_load = items._load
    items._load = lambda item_id: stale_target if item_id == target["id"] else original_load(item_id)
    try:
        status, body = call("POST /api/items/{id}/merge", params={"id": source["id"]}, body={"into": target["id"], "version": 1})
    finally:
        items._load = original_load
    assert status == 409, body
    assert db.get_item("ITEM", source["id"])["active"] is True, "merge must not write when the target check fails"

    # (d) Deactivate, then reactivate: the audit log names both steps.
    item = create(f"Jalebi {RUN}")
    status, off = call(
        "PUT /api/items/{id}", params={"id": item["id"]}, body=item_body(f"Jalebi {RUN}", version=1, active=False)
    )
    assert status == 200 and off["active"] is False, off
    status, on = call(
        "PUT /api/items/{id}", params={"id": item["id"]}, body=item_body(f"Jalebi {RUN}", version=2, active=True)
    )
    assert status == 200 and on["active"] is True, on
    actions = [record["action"] for record in db.history("ITEM", item["id"])]
    assert actions == ["activate", "deactivate", "create"], actions
    print("review fix checks passed")
finally:
    for kind, entity_id in created:
        db.table(kind).delete_item(Key={"id": entity_id})
        for record in db.history(kind, entity_id):
            db.table("AUDIT").delete_item(Key={"pk": f"{kind}#{entity_id}", "sk": record["sk"]})
            db.table("AUDIT").delete_item(Key={"pk": f"DAY#{db.ist_date(record['at'])}", "sk": record["sk"]})
    print(f"cleaned up {len(created)} test entries")
