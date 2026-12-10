"""Seed demo items and vendors through the real handlers, so each gets audit records.
python -m scripts.seed_demo    (safe to re-run: existing names are skipped)
"""

import json

import scripts.local_server  # noqa: F401  sets the boto3 profile session and TABLE_NAME
from backend.app import lambda_handler

OWNER = {"username": "seed-owner", "cognito:groups": ["owner"]}


def p(rupees: int) -> int:
    return rupees * 100


ITEMS = [
    ("Kaju Katli", "Sweets", 10, {"250g": 300, "500g": 580, "1kg": 1150}),
    ("Motichoor Ladoo", "Sweets", 7, {"500g": 280, "1kg": 540}),
    ("Mohanthal", "Sweets", 15, {"250g": 160, "500g": 310, "1kg": 600}),
    ("Soan Papdi", "Sweets", 30, {"250g": 90, "500g": 170}),
    ("Jalebi", "Sweets", 1, {"250g": 80, "500g": 150}),
    ("Shrikhand", "Dairy", 5, {"250g": 110, "500g": 210}),
    ("Khaman Dhokla", "Farsan", 2, {"250g": 70, "500g": 130, "1kg": 250}),
    ("Fafda", "Farsan", 3, {"250g": 90, "500g": 170}),
    ("Bhakarwadi", "Namkeen", 60, {"250g": 95, "500g": 180, "1kg": 350}),
    ("Sev Gathiya", "Namkeen", 45, {"250g": 75, "500g": 140, "1kg": 270}),
]
VENDORS = [
    {"name": "Shree Mithai Wholesale", "phone": "+91 98250 11223", "is_main": True, "notes": "Delivers before 9 am"},
    {"name": "Jalaram Farsan House", "phone": "+91 99090 44556", "notes": "Farsan and namkeen"},
    {"name": "Patel Dairy", "phone": "+91 98790 77889", "notes": "Shrikhand, fallback for sweets"},
]


def post(route: str, body: dict) -> tuple[int, dict]:
    event = {"routeKey": route, "body": json.dumps(body), "requestContext": {"authorizer": {"jwt": {"claims": OWNER}}}}
    result = lambda_handler(event, None)
    return result["statusCode"], json.loads(result["body"])


def main() -> None:
    created = skipped = 0
    for name, category, shelf, prices in ITEMS:
        body = {
            "name": name,
            "category": category,
            "shelf_life_days": shelf,
            "second_alert_days": min(1, shelf),
            "low_stock_threshold": 5,
            "pack_sizes": [{"size": size, "price_paise": p(rupees)} for size, rupees in prices.items()],
            "confirm_similar": True,
        }
        status, data = post("POST /api/items", body)
        if status == 201:
            created += 1
        elif data.get("code") == "duplicate":
            skipped += 1
        else:
            raise SystemExit(f"{name}: {status} {data}")
    for vendor in VENDORS:
        status, data = post("POST /api/vendors", vendor)
        if status == 201:
            created += 1
        elif data.get("code") == "duplicate":
            skipped += 1
        else:
            raise SystemExit(f"{vendor['name']}: {status} {data}")
    print(f"seeded {created} entries, skipped {skipped} that already existed")


if __name__ == "__main__":
    main()
