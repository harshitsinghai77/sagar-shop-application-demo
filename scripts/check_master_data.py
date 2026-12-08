"""Throwaway check for items, vendors and audit against the real table.
python -m scripts.check_master_data   (cleans up everything it creates)
"""

import json
import uuid

import scripts.local_server  # noqa: F401  sets the boto3 profile session and TABLE_NAME
from backend import db
from backend.app import lambda_handler

RUN = uuid.uuid4().hex[:6]
created: list[tuple[str, str]] = []


def call(route: str, *, role: str = "owner", body=None, params=None, query=None):
    event = {
        "routeKey": route,
        "pathParameters": params,
        "queryStringParameters": query,
        "body": json.dumps(body) if body is not None else None,
        "requestContext": {"authorizer": {"jwt": {"claims": {"username": f"check-{role}", "cognito:groups": f"[{role}]"}}}},
    }
    result = lambda_handler(event, None)
    return result["statusCode"], json.loads(result["body"])


def item_body(name, **extra):
    return {"name": name, "category": "Check", "shelf_life_days": 10, "pack_sizes": [{"size": "500g", "price_paise": 45000}, {"size": "250g", "price_paise": 23000}], **extra}


try:
    status, item = call("POST /api/items", body=item_body(f"Kaju Katli {RUN}"))
    assert status == 201, item
    created.append(("ITEM", item["id"]))
    assert item["version"] == 1 and [p["size"] for p in item["pack_sizes"]] == ["250g", "500g"]
    assert item["first_alert_pct"] == 50 and item["second_alert_days"] == 1 and item["active"] is True

    assert call("POST /api/items", role="staff", body=item_body(f"Staff {RUN}"))[0] == 403
    status, dup = call("POST /api/items", body=item_body(f"kaju  katli {RUN}"))
    assert status == 409 and dup["code"] == "duplicate", dup
    status, similar = call("POST /api/items", body=item_body(f"Kaju Katali {RUN}"))
    assert status == 409 and similar["code"] == "similar" and similar["similar"][0]["id"] == item["id"], similar
    status, second = call("POST /api/items", body=item_body(f"Kaju Katali {RUN}", confirm_similar=True))
    assert status == 201, second
    created.append(("ITEM", second["id"]))

    assert call("POST /api/items", body={**item_body(f"Bad {RUN}"), "pack_sizes": [{"size": "3kg", "price_paise": 1}]})[0] == 400
    assert call("POST /api/items", body={**item_body(f"Bad {RUN}"), "shelf_life_days": 0})[0] == 400

    status, updated = call("PUT /api/items/{id}", params={"id": item["id"]}, body=item_body(f"Kaju Katli {RUN}", version=1, low_stock_threshold=5))
    assert status == 200 and updated["version"] == 2 and updated["low_stock_threshold"] == 5, updated
    stale = call("PUT /api/items/{id}", params={"id": item["id"]}, body=item_body(f"Kaju Katli {RUN}", version=1))
    assert stale[0] == 409, stale

    status, merged = call("POST /api/items/{id}/merge", params={"id": second["id"]}, body={"into": item["id"], "version": 1})
    assert status == 200 and merged["merged_into"] == item["id"] and merged["active"] is False, merged
    assert call("PUT /api/items/{id}", params={"id": second["id"]}, body=item_body(f"X {RUN}", version=2))[0] == 409

    status, listing = call("GET /api/items", role="staff")
    assert status == 200 and {item["id"], second["id"]} <= {i["id"] for i in listing["items"]}

    status, hist = call("GET /api/history/{kind}/{id}", role="staff", params={"kind": "item", "id": item["id"]})
    assert status == 200 and [h["action"] for h in hist["history"]] == ["update", "create"], hist
    assert hist["history"][0]["old"]["low_stock_threshold"] == 0 and hist["history"][0]["new"]["low_stock_threshold"] == 5
    assert hist["history"][0]["actor"] == "check-owner"

    status, vendor = call("POST /api/vendors", body={"name": f"Mithai Ghar {RUN}", "phone": "+91 98765 43210", "is_main": True})
    assert status == 201, vendor
    created.append(("VENDOR", vendor["id"]))
    assert call("POST /api/vendors", body={"name": f"Bad {RUN}", "phone": "abc"})[0] == 400
    assert call("POST /api/vendors", body={"name": f"mithai ghar {RUN}"})[0] == 409
    status, vendor2 = call("PUT /api/vendors/{id}", params={"id": vendor["id"]}, body={"name": f"Mithai Ghar {RUN}", "active": False, "version": 1})
    assert status == 200 and vendor2["active"] is False, vendor2

    status, log = call("GET /api/audit", role="staff")
    mine = [r for r in log["records"] if r["entity_id"] in {i for _, i in created}]
    assert status == 200 and len(mine) == 6, (status, len(mine))
    assert call("GET /api/audit", query={"date": "nope"})[0] == 400
    print("master data checks passed")
finally:
    table = db.table()
    for entity_type, entity_id in created:
        pk = "ITEM" if entity_type == "ITEM" else "VENDOR"
        table.delete_item(Key={"pk": pk, "sk": entity_id})
        for record in db.query_partition(db.audit_key(entity_type, entity_id)):
            table.delete_item(Key={"pk": record["pk"], "sk": record["sk"]})
            table.delete_item(Key={"pk": db.audit_day_key(record["at"]), "sk": record["sk"]})
    print(f"cleaned up {len(created)} test entries")
