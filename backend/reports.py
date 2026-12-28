"""Owner reports: profit and loss, daily trend, items, wastage, vendors and discounts (PL-1 to PL-4, AN-1 to AN-5). Spec: docs/m7-reports.md."""

from datetime import date, timedelta
from http import HTTPStatus
from typing import Any

from boto3.dynamodb.conditions import Attr

from backend import complaints, db, purchases, sales, validate, wastage
from backend.items import LOOSE, money_for
from backend.web import Event, Response, current_user, json_response, require_owner

BATCH_FIELDS = (
    "id",
    "pack_size",
    "cost_paise",
    "cost_per_kg_paise",
    "quantity",
    "arrived_at",
    "deleted",
    "vendor_id",
    "vendor_name",
)
DAY_KEYS = ("sales_paise", "cogs_paise", "wastage_paise", "discount_paise", "sale_count")


def get_report(event: Event) -> Response:
    require_owner(current_user(event))
    start, end = validate.date_range(event.get("queryStringParameters") or {}, default_days=1)
    return json_response(HTTPStatus.OK, _report(start, end))


def _report(start: str, end: str) -> dict[str, Any]:
    sale_rows = db.scan_all(sales.ENTITY, condition=Attr("sale_date").between(start, end) & Attr("deleted").eq(False))
    waste_rows = db.scan_all(
        wastage.ENTITY, condition=Attr("wasted_date").between(start, end) & Attr("deleted").eq(False)
    )
    complaint_rows = db.scan_all(complaints.ENTITY, condition=Attr("purchase_date").between(start, end))
    batch_rows = db.scan_all(purchases.BATCH, fields=BATCH_FIELDS)

    unit_costs = {batch["id"]: purchases.unit_cost(batch) for batch in batch_rows}
    days = {day: dict.fromkeys(DAY_KEYS, 0) for day in _days(start, end)}
    items: dict[str, dict[str, Any]] = {}
    vendors: dict[str, dict[str, Any]] = {}
    modes = dict.fromkeys(sales.PAYMENT_MODES, 0)
    reasons = {reason: {"packs": 0, "grams": 0, "loss_paise": 0} for reason in wastage.REASONS}

    for batch in batch_rows:
        if not batch["deleted"] and start <= db.ist_date(batch["arrived_at"]) <= end:
            key = "grams_bought" if batch["pack_size"] == LOOSE else "packs_bought"
            _vendor(vendors, batch)[key] += int(batch["quantity"])
    for sale in sale_rows:
        _add_sale(sale, unit_costs, days, items, modes)
    for entry in waste_rows:
        _add_waste(entry, days, items, vendors, reasons)
    for complaint in complaint_rows:
        if complaint["vendor_id"]:
            _vendor(vendors, complaint)["complaints"] += 1

    return {
        "from": start,
        "to": end,
        "summary": _summary(days, items),
        "by_day": [_day_row(day, totals) for day, totals in days.items()],
        "by_mode": modes,
        "items": _item_rows(items),
        "wastage_by_reason": reasons,
        "vendors": _vendor_rows(vendors),
        "discounts": _discounts(items, bill_discounts(sale_rows)),
    }


def bill_discounts(sale_rows: list[dict[str, Any]]) -> tuple[int, int]:
    """SELL-11: (sales with a bill discount, total bill discount paise). Sales saved before SELL-11 count as none."""
    bills = [int(sale.get("bill_discount_paise", 0)) for sale in sale_rows]
    return sum(1 for bill in bills if bill), sum(bills)


def _days(start: str, end: str) -> list[str]:
    first = date.fromisoformat(start)
    return [(first + timedelta(days=n)).isoformat() for n in range((date.fromisoformat(end) - first).days + 1)]


def _line_cost(line: dict[str, Any], unit_costs: dict[str, int]) -> int:
    return sum(money_for(line["pack_size"], int(a["quantity"]), unit_costs[a["batch_id"]]) for a in line["allocations"])


def _item(items: dict[str, dict[str, Any]], row: dict[str, Any]) -> dict[str, Any]:
    """Packs and grams are kept apart: a loose item only fills the grams fields, a packed item only the packs fields."""
    return items.setdefault(
        row["item_id"],
        {
            "item_name": row["item_name"],
            "unit": "g" if row["pack_size"] == LOOSE else "pack",
            "packs_sold": 0,
            "grams_sold": 0,
            "sales_paise": 0,
            "cogs_paise": 0,
            "discount_paise": 0,
            "discount_lines": 0,
            "wastage_packs": 0,
            "wastage_grams": 0,
            "wastage_paise": 0,
        },
    )


def _vendor(vendors: dict[str, dict[str, Any]], row: dict[str, Any]) -> dict[str, Any]:
    return vendors.setdefault(
        row["vendor_id"],
        {
            "vendor_name": row["vendor_name"],
            "packs_bought": 0,
            "grams_bought": 0,
            "wastage_packs": 0,
            "wastage_grams": 0,
            "wastage_paise": 0,
            "complaints": 0,
        },
    )


def _add_sale(
    sale: dict[str, Any], unit_costs: dict[str, int], days: dict[str, dict[str, int]], items: dict, modes: dict
) -> None:
    day = days[sale["sale_date"]]
    total = int(sale["total_paise"])
    day["sale_count"] += 1
    day["sales_paise"] += total
    day["discount_paise"] += int(sale["discount_paise"])
    modes[sale["payment_mode"]] += total
    shares = sales.bill_discount_shares(sale)
    for line, share in zip(sale["lines"], shares, strict=True):
        item = _item(items, line)
        cogs = _line_cost(line, unit_costs)
        discount = sales.line_discount_paise(line)
        field = "grams_sold" if line["pack_size"] == LOOSE else "packs_sold"
        item[field] += int(line["quantity"])
        item["sales_paise"] += (
            int(line["line_total_paise"]) - share
        )  # net of the bill discount, so items add up to summary sales
        item["cogs_paise"] += cogs
        day["cogs_paise"] += cogs
        if discount:
            item["discount_lines"] += 1
            item["discount_paise"] += discount


def _add_waste(
    entry: dict[str, Any], days: dict[str, dict[str, int]], items: dict, vendors: dict, reasons: dict
) -> None:
    quantity, loss = int(entry["quantity"]), int(entry["loss_paise"])
    loose = entry["pack_size"] == LOOSE
    unit = "grams" if loose else "packs"
    days[entry["wasted_date"]]["wastage_paise"] += loss
    item = _item(items, entry)
    item[f"wastage_{unit}"] += quantity
    item["wastage_paise"] += loss
    reasons[entry["reason"]][unit] += quantity
    reasons[entry["reason"]]["loss_paise"] += loss
    vendor = _vendor(vendors, entry)
    vendor[f"wastage_{unit}"] += quantity
    vendor["wastage_paise"] += loss


def _day_row(day: str, totals: dict[str, int]) -> dict[str, Any]:
    return {
        "date": day,
        "sales_paise": totals["sales_paise"],
        "cogs_paise": totals["cogs_paise"],
        "wastage_paise": totals["wastage_paise"],
        "net_profit_paise": totals["sales_paise"] - totals["cogs_paise"] - totals["wastage_paise"],
        "discount_paise": totals["discount_paise"],
        "sale_count": totals["sale_count"],
    }


def _summary(days: dict[str, dict[str, int]], items: dict[str, dict[str, Any]]) -> dict[str, int]:
    total = {key: sum(day[key] for day in days.values()) for key in DAY_KEYS}
    gross = total["sales_paise"] - total["cogs_paise"]
    return {
        "sales_paise": total["sales_paise"],
        "cogs_paise": total["cogs_paise"],
        "gross_profit_paise": gross,
        "wastage_paise": total["wastage_paise"],
        "net_profit_paise": gross - total["wastage_paise"],
        "discount_paise": total["discount_paise"],
        "sale_count": total["sale_count"],
        "packs_sold": sum(item["packs_sold"] for item in items.values()),
        "grams_sold": sum(item["grams_sold"] for item in items.values()),
    }


def _item_rows(items: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """AN-2: sorted by sales. Profit takes wastage off too, so item profits add up to net profit."""
    rows = [
        {
            "item_id": item_id,
            "item_name": item["item_name"],
            "unit": item["unit"],
            "packs_sold": item["packs_sold"],
            "grams_sold": item["grams_sold"],
            "sales_paise": item["sales_paise"],
            "cogs_paise": item["cogs_paise"],
            "profit_paise": item["sales_paise"] - item["cogs_paise"] - item["wastage_paise"],
            "discount_paise": item["discount_paise"],
            "wastage_packs": item["wastage_packs"],
            "wastage_grams": item["wastage_grams"],
            "wastage_paise": item["wastage_paise"],
        }
        for item_id, item in items.items()
    ]
    return sorted(rows, key=lambda row: row["sales_paise"], reverse=True)


def _discounts(items: dict[str, dict[str, Any]], bills: tuple[int, int]) -> dict[str, Any]:
    """AN-5: discounted sale lines, biggest discount first. Bill discounts (SELL-11) are counted in total_paise but not in by_item."""
    by_item = [
        {
            "item_id": item_id,
            "item_name": item["item_name"],
            "lines": item["discount_lines"],
            "discount_paise": item["discount_paise"],
        }
        for item_id, item in items.items()
        if item["discount_lines"]
    ]
    by_item.sort(key=lambda row: row["discount_paise"], reverse=True)
    bill_count, bill_paise = bills
    return {
        "count": sum(row["lines"] for row in by_item),
        "total_paise": sum(row["discount_paise"] for row in by_item) + bill_paise,
        "bill_count": bill_count,
        "bill_paise": bill_paise,
        "by_item": by_item,
    }


def _vendor_rows(vendors: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """AN-4: wastage % is wastage over bought, in packs and in grams separately. 0 when nothing was bought."""
    rows = [
        {
            "vendor_id": vendor_id,
            "vendor_name": vendor["vendor_name"],
            "packs_bought": vendor["packs_bought"],
            "grams_bought": vendor["grams_bought"],
            "wastage_packs": vendor["wastage_packs"],
            "wastage_grams": vendor["wastage_grams"],
            "wastage_paise": vendor["wastage_paise"],
            "wastage_pct": _pct(vendor["wastage_packs"], vendor["packs_bought"]),
            "wastage_grams_pct": _pct(vendor["wastage_grams"], vendor["grams_bought"]),
            "complaints": vendor["complaints"],
        }
        for vendor_id, vendor in vendors.items()
    ]
    return sorted(rows, key=lambda row: row["vendor_name"])


def _pct(wasted: int, bought: int) -> float:
    return round(wasted * 100 / bought, 1) if bought else 0.0
