"""Pilot reset: hard-delete check-run and UI-test leftovers, and every buy, batch, sale, wastage entry
and complaint. Keeps the seed_demo items and vendors and their audit history.

    python -m scripts.clean_test_data           # print what would be deleted (default)
    python -m scripts.clean_test_data --apply   # delete, after saving a backup to .cache/

Owner-profile script, so it can delete. The backup holds every deleted row, audit rows included.
"""

import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import scripts.local_server  # noqa: F401  sets the boto3 profile session and TABLE_NAME
from backend import complaints, db, items, purchases, sales, vendors, wastage
from scripts.seed_demo import ITEMS, VENDORS

DEMO_ITEMS = {name for name, *_ in ITEMS}
DEMO_VENDORS = {vendor["name"] for vendor in VENDORS}
# Not test data and not seed_demo. Kept until the owner confirms deletion.
HELD_ITEMS = {"Kesar Peda"}
TRANSACTION_KINDS = (purchases.ENTITY, purchases.BATCH, sales.ENTITY, wastage.ENTITY, complaints.ENTITY)
KEEP_AUDIT_TYPES = (items.ENTITY, vendors.ENTITY)
BACKUP_DIR = Path(__file__).resolve().parent.parent / ".cache"


def _plan() -> dict[str, list[dict[str, Any]]]:
    """Rows to delete, per table. Items and vendors outside the demo list go too, so review the dry run."""
    all_items = db.scan_all(items.ENTITY)
    all_vendors = db.scan_all(vendors.ENTITY)
    keep_ids = {i["id"] for i in all_items if i["name"] in DEMO_ITEMS | HELD_ITEMS} | {
        v["id"] for v in all_vendors if v["name"] in DEMO_VENDORS
    }
    plan: dict[str, list[dict[str, Any]]] = {
        items.ENTITY: [i for i in all_items if i["id"] not in keep_ids],
        vendors.ENTITY: [v for v in all_vendors if v["id"] not in keep_ids],
    }
    for kind in TRANSACTION_KINDS:
        plan[kind] = db.scan_all(kind)
    plan["AUDIT"] = [
        row
        for row in db.scan_all("AUDIT")
        if not (row["entity_type"] in KEEP_AUDIT_TYPES and row["entity_id"] in keep_ids)
    ]
    return plan


def _describe(plan: dict[str, list[dict[str, Any]]]) -> None:
    for name in (items.ENTITY, vendors.ENTITY):
        rows = plan[name]
        print(f"{name}: delete {len(rows)}")
        for row in sorted(rows, key=lambda r: r["name"]):
            reason = "check run" if row["name"].startswith("Check") else "not in seed_demo"
            print(f"  - {row['name']} ({reason})")
    for kind in TRANSACTION_KINDS:
        print(f"{kind}: delete {len(plan[kind])}")
    bill_tests = Counter(
        p["bill_number"][:4] for p in plan[purchases.ENTITY] if str(p.get("bill_number") or "").startswith(("UITEST", "CHK"))
    )
    if bill_tests:
        print(f"  buys with test bill numbers: {dict(bill_tests)}")
    print(f"AUDIT: delete {len(plan['AUDIT'])} (keeps seed_demo item and vendor history)")


def _key(kind: str, row: dict[str, Any]) -> dict[str, Any]:
    return {"pk": row["pk"], "sk": row["sk"]} if kind == "AUDIT" else {"id": row["id"]}


def _backup(plan: dict[str, list[dict[str, Any]]]) -> Path:
    BACKUP_DIR.mkdir(exist_ok=True)
    path = BACKUP_DIR / f"pilot-reset-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json"
    path.write_text(json.dumps(plan, default=str, indent=1), encoding="utf-8")
    return path


def main() -> None:
    apply = "--apply" in sys.argv[1:]
    plan = _plan()
    _describe(plan)
    if not apply:
        print("Dry run. Nothing deleted. Re-run with --apply to delete.")
        return
    backup = _backup(plan)
    print(f"Backup written: {backup}")
    for kind, rows in plan.items():
        if not rows:
            continue
        with db.table(kind).batch_writer() as writer:
            for row in rows:
                writer.delete_item(Key=_key(kind, row))
        print(f"deleted {len(rows)} from {kind}")


if __name__ == "__main__":
    main()
