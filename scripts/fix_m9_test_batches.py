"""One-off: remove the 4 M9 TEST loose batches that break GET /api/reports on the live (old) Lambda.

    python -m scripts.fix_m9_test_batches           # dry run, shows what would go
    python -m scripts.fix_m9_test_batches --apply   # backs up to .cache/, then deletes

Each delete only runs if the batch is still soft-deleted, loose, and named "M9 TEST".
"""

import argparse
import json
import os

import boto3
from boto3.dynamodb.conditions import Attr

import scripts.local_server  # noqa: F401  sets the boto3 session and table names

IDS = [
    "d04b33977ae340f1b33f245b1adb45bc",
    "06656531b3d644a2bb56e8083e404a80",
    "0a5c3eb2699544b6840ac81d59492ecc",
    "f0a48be1afb54db5b6c7a59f46dced3f",
]
BACKUP = ".cache/m9-test-batches-backup.json"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    apply = parser.parse_args().apply
    table = boto3.Session(region_name="us-east-1").resource("dynamodb").Table(os.environ["BATCHES_TABLE"])
    rows = [table.get_item(Key={"id": i}, ConsistentRead=True).get("Item") for i in IDS]
    for i, row in zip(IDS, rows):
        print(i, "missing" if row is None else f"{row['item_name']} pack_size={row['pack_size']} deleted={row['deleted']}")
    if not apply:
        print("Dry run. Nothing deleted. Re-run with --apply.")
        return
    os.makedirs(".cache", exist_ok=True)
    with open(BACKUP, "w", encoding="utf-8") as f:
        json.dump(rows, f, default=str, indent=1)
    print("backup:", BACKUP)
    condition = Attr("deleted").eq(True) & Attr("pack_size").eq("loose") & Attr("item_name").begins_with("M9 TEST")
    for i, row in zip(IDS, rows):
        if row is not None:
            table.delete_item(Key={"id": i}, ConditionExpression=condition)
            print("deleted", i)
    left = table.scan(FilterExpression=Attr("cost_paise").not_exists(), Select="COUNT")["Count"]
    print("batches without cost_paise now:", left, "(0 means live reports work again)")


if __name__ == "__main__":
    main()
