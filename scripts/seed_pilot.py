"""Pilot demo data: days of one Gujarati sweets shop, sent through the real Lambda handler.

    python -m scripts.clean_test_data --apply   # first
    python -m scripts.seed_pilot --days 7       # once, after the reset (default 7, max 21)

The event days are planned on a 21-day timeline and scaled onto the days you ask for.

The backend clock is patched per event (db.now_iso and validate.datetime), so buys, sales,
wastage and complaints get backdated times, and the real time-window, expiry and audit code runs.
Choices come from a fixed random seed. Record ids are random uuids.
"""

import argparse
import json
import logging
import random
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from functools import partial
from typing import Any, Callable

import scripts.local_server  # noqa: F401  sets the boto3 profile session and TABLE_NAME
from backend import complaints, db, purchases, sales, validate, wastage
from backend.app import lambda_handler

SEED = 20261210
PLAN_DAYS = 21  # the event days below are planned for this many days
DEFAULT_DAYS = 7  # the last one is today (IST)
STOCK_COUNT_ON = 9
PAID_LATER_ON = 17
TOTAL_POP = 92  # sum of the ITEM_PLAN popularity weights
DAILY_PACKS = 75  # packs sold per day across all items, before the weekend lift
SHREE, JALARAM, PATEL = "Shree Mithai Wholesale", "Jalaram Farsan House", "Patel Dairy"
USERS = {"owner": ("owner",), "ramesh": ("staff",), "priya": ("staff",)}
PACK_WEIGHTS = {"250g": 0.5, "500g": 0.35, "1kg": 0.15}
BILL_CODES = {SHREE: "SMW", JALARAM: "JFH", PATEL: "PD"}

# every/phase: buy on day indexes where index % every == phase. bulk: one-off buys by index. last: no buy after it.
ITEM_PLAN = {
    "Kaju Katli": {"pop": 14, "vendor": SHREE, "every": 2, "phase": 0},
    "Motichoor Ladoo": {"pop": 10, "vendor": SHREE, "every": 2, "phase": 1},
    "Mohanthal": {"pop": 8, "vendor": SHREE, "every": 3, "phase": 2},
    "Soan Papdi": {"pop": 2, "vendor": SHREE, "bulk": {0: {"250g": 35, "500g": 25}}},  # slow mover, bought once
    "Jalebi": {"pop": 12, "vendor": SHREE, "every": 1, "phase": 0, "last": 19},  # sells out today
    "Shrikhand": {"pop": 6, "vendor": PATEL, "every": 2, "phase": 0, "bulk": {13: {"250g": 30}}},
    "Khaman Dhokla": {"pop": 10, "vendor": JALARAM, "every": 1, "phase": 0},
    "Fafda": {"pop": 8, "vendor": JALARAM, "every": 2, "phase": 1},
    "Bhakarwadi": {"pop": 12, "vendor": JALARAM, "every": 2, "phase": 0},
    "Sev Gathiya": {"pop": 10, "vendor": JALARAM, "every": 3, "phase": 1},
}
# (vendor, day index) of a credit buy. "paid_later" is marked paid on PAID_LATER_ON.
CREDIT = {(PATEL, 8): "unpaid", (JALARAM, 15): "unpaid", (SHREE, 18): "unpaid", (JALARAM, 6): "paid_later"}
COMPLAINTS = {
    4: dict(item="Kaju Katli", text="Box arrived with broken pieces", customer="Anita Shah", phone="+91 98240 55012",
            linked=True, resolve_on=5, note="Replaced the box and told Shree Mithai about the packing."),
    8: dict(item="Motichoor Ladoo", text="Ladoo felt dry and crumbly", customer="Rajesh Patel", phone="+91 98795 33410",
            linked=False, resolve_on=10, note="Checked the batch, it was fine. Gave a fresh pack."),
    12: dict(item="Mohanthal", text="Oil leaking through the pack", customer="", phone="",
             linked=True, resolve_on=None, note=""),
    14: dict(item="Bhakarwadi", text="Too salty for the kids", customer="Meera Desai", phone="+91 99251 80877",
             linked=True, resolve_on=15, note="Explained the spice level. Customer was happy."),
    17: dict(item="Shrikhand", text="Tasted sour", customer="", phone="", linked=True, resolve_on=None, note=""),
    19: dict(item="Soan Papdi", text="Stale smell from the box", customer="", phone="", linked=True, resolve_on=None, note=""),
}
WASTE_NOTES = {
    "spoiled": "Went soft in the humid week",
    "damaged": "Box crushed in transit",
    "customer_return": "Customer returned it, pack opened",
    "other": "Sample for a customer",
}

# Simulated clock. Only the backend reads it, through db.now_iso and validate.datetime.
_clock: dict[str, datetime] = {}
REAL_NOW_ISO = db.now_iso
REAL_DATETIME = validate.datetime


class _SimDatetime(datetime):
    @classmethod
    def now(cls, tz: Any = None) -> datetime:  # type: ignore[override]
        return _clock["at"].astimezone(tz)


def _sim_now_iso() -> str:
    return _clock["at"].astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def set_clock(at: datetime) -> None:
    _clock["at"] = at


def _dt(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=db.IST)


def call(route: str, user: str, *, body: dict | None = None, path: dict | None = None, query: dict | None = None) -> tuple[int, dict]:
    event = {
        "routeKey": route,
        "body": json.dumps(body) if body is not None else None,
        "pathParameters": path,
        "queryStringParameters": query,
        "requestContext": {"authorizer": {"jwt": {"claims": {"username": user, "cognito:groups": list(USERS[user])}}}},
    }
    result = lambda_handler(event, None)
    return result["statusCode"], json.loads(result["body"])


def ok(route: str, user: str, **kwargs: Any) -> dict[str, Any]:
    status, data = call(route, user, **kwargs)
    if status >= 300:
        raise RuntimeError(f"{route} as {user} failed: {status} {data}")
    return data


@dataclass
class Pilot:
    rng: random.Random
    items: dict[str, dict[str, Any]]
    vendor_ids: dict[str, str]
    cost_ratio: dict[str, float]
    days: int
    cutoff: datetime  # real now minus 2 minutes: the latest simulated time today's events may use
    day: date = date.min
    last_day: bool = False  # True while run_day works on today
    stats: Counter = field(default_factory=Counter)
    to_mark_paid: dict[str, int] = field(default_factory=dict)  # purchase id -> version
    complaint_ids: dict[int, tuple[str, int]] = field(default_factory=dict)  # complaint index -> (id, version)

    def goto(self, when: datetime) -> None:
        """Move the simulated clock. Today never goes past the cutoff, so the backend never sees a future time."""
        set_clock(min(when, self.cutoff) if self.last_day else when)

    def slot(self, planned: int) -> int:
        """The day of this run that a day of the 21-day plan falls on."""
        return planned * (self.days - 1) // (PLAN_DAYS - 1)

    def resolve_slot(self, planned_complaint: int) -> int:
        """A complaint is resolved on a later day than it was logged."""
        resolve_on = COMPLAINTS[planned_complaint]["resolve_on"]
        return min(self.days - 1, max(self.slot(resolve_on), self.slot(planned_complaint) + 1))

    # ---- stock helpers -------------------------------------------------------------------------
    def open_batches(self, item_id: str | None = None) -> list[dict[str, Any]]:
        query = {"item_id": item_id} if item_id else None
        rows = ok("GET /api/batches", "owner", query=query)["batches"]
        return sorted(rows, key=lambda b: (b["arrived_at"], b["item_name"], b["pack_size"]))

    # ---- buys ----------------------------------------------------------------------------------
    def _buy_lines(self, idx: int, day: date) -> dict[str, list[dict[str, Any]]]:
        by_vendor: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for name, plan in ITEM_PLAN.items():
            item = self.items[name]
            sizes = {p["size"]: p["price_paise"] for p in item["pack_sizes"]}
            quantities: dict[str, int] = {}
            if "every" in plan and idx % plan["every"] == plan["phase"] and idx <= self.slot(plan.get("last", PLAN_DAYS - 1)):
                daily = DAILY_PACKS * plan["pop"] / TOTAL_POP
                for size in sizes:
                    share = PACK_WEIGHTS[size] / sum(PACK_WEIGHTS[s] for s in sizes)
                    quantities[size] = max(1, round(daily * plan["every"] * 1.1 * share))
            for planned, lots in plan.get("bulk", {}).items():
                if self.slot(planned) == idx:
                    quantities |= lots
            for size, quantity in quantities.items():
                line: dict[str, Any] = {
                    "item_id": item["id"],
                    "pack_size": size,
                    "quantity": quantity,
                    "cost_paise": round(sizes[size] * self.cost_ratio[name] / 100) * 100,
                }
                if idx == self.days - 1 and name == "Khaman Dhokla":  # near-expiry lot from Jalaram, marked for discount later
                    line["expiry_date"] = (day + timedelta(days=1)).isoformat()
                by_vendor[plan["vendor"]].append(line)
        return by_vendor

    def deliver(self, idx: int, day: date) -> None:
        for n, (vendor, lines) in enumerate(sorted(self._buy_lines(idx, day).items())):
            credit = next((kind for (v, planned), kind in CREDIT.items() if v == vendor and self.slot(planned) == idx), None)
            payment = {"payment_type": "on_delivery", "payment_status": "paid"}
            if credit:
                payment = {"payment_type": "credit", "payment_status": "unpaid"}
            bill = f"{BILL_CODES[vendor]}-{2100 + idx * 7 + n}"
            self.goto(_dt(day, 8, 30 + 12 * n))
            actor = "owner" if credit else "ramesh"
            body = {"vendor_id": self.vendor_ids[vendor], "bill_number": bill, "lines": lines, **payment}
            data = ok("POST /api/purchases", actor, body=body)
            self.stats["buys"] += 1
            if credit == "paid_later":
                self.to_mark_paid[data["id"]] = data["version"]

    def mark_paid_later(self) -> None:
        for purchase_id, version in list(self.to_mark_paid.items()):
            ok(
                "PUT /api/purchases/{id}", "owner", path={"id": purchase_id},
                body={"version": version, "payment_type": "credit", "payment_status": "paid", "paid_on": self.day.isoformat()},
            )
            del self.to_mark_paid[purchase_id]

    # ---- sales ---------------------------------------------------------------------------------
    def sell_bill(self) -> None:
        names = list(ITEM_PLAN)
        lines: list[dict[str, Any]] = []
        for _ in range(self.rng.choices([1, 2, 3, 4], [35, 35, 20, 10])[0]):
            item = self.items[self.rng.choices(names, [ITEM_PLAN[n]["pop"] for n in names])[0]]
            sizes = [p for p in item["pack_sizes"] if p["size"] in PACK_WEIGHTS]
            pack = self.rng.choices(sizes, [PACK_WEIGHTS[p["size"]] for p in sizes])[0]
            line: dict[str, Any] = {
                "item_id": item["id"],
                "pack_size": pack["size"],
                "quantity": self.rng.choices([1, 2, 3], [60, 30, 10])[0],
            }
            if self.rng.random() < 0.10:  # about 10% of lines get a discount of 5 to 10%
                pct = self.rng.randint(5, 10)
                line["charged_price_paise"] = max(100, round(pack["price_paise"] * (100 - pct) / 100 / 100) * 100)
            lines.append(line)
        mode = self.rng.choices(["upi", "cash", "card"], [50, 35, 15])[0]
        self.post_sale(self.rng.choice(["priya", "ramesh"]), mode, lines)

    def post_sale(self, actor: str, mode: str, lines: list[dict[str, Any]]) -> None:
        """A line the shop can't fill is cut to the packs left, the way the counter would do it."""
        for _ in range(10):
            if not lines:
                return
            status, data = call("POST /api/sales", actor, body={"payment_mode": mode, "lines": lines})
            if status == 201:
                self.stats["bills"] += 1
                return
            short = data.get("stock")
            if status != 409 or not short:
                raise RuntimeError(f"sale failed: {status} {data}")
            for line in list(lines):
                if line["item_id"] == short["item_id"] and line["pack_size"] == short["pack_size"]:
                    if short["packs_left"] > 0:
                        line["quantity"] = short["packs_left"]
                    else:
                        lines.remove(line)
                    break
        raise RuntimeError("sale kept failing after cutting lines")

    def close_out(self, item_name: str) -> None:
        """Today's last sale takes every pack left of the item, so it shows out of stock."""
        item_id = self.items[item_name]["id"]
        rows = [r for r in ok("GET /api/stock", "owner")["stock"] if r["item_id"] == item_id and r["packs_left"] > 0]
        lines = [{"item_id": item_id, "pack_size": r["pack_size"], "quantity": r["packs_left"]} for r in rows]
        self.post_sale("priya", "cash", lines)

    # ---- wastage, counts, expiry ---------------------------------------------------------------
    def write_off_expired(self) -> None:
        self.goto(_dt(self.day, 9, 40))
        shrikhand = self.items["Shrikhand"]["id"]
        for batch in self.open_batches():
            # Shrikhand's expired packs stay on the shelf so Alerts shows expired stock.
            if batch["expiry_date"] < self.day.isoformat() and batch["item_id"] != shrikhand:
                ok("POST /api/wastage", "ramesh", body={
                    "reason": "expired", "batch_id": batch["id"], "quantity": int(batch["quantity_left"]),
                    "note": "Past expiry, thrown out",
                })
                self.stats["wastage"] += 1

    def maybe_waste(self) -> None:
        if self.rng.random() > 0.35:
            return
        candidates = [
            b for b in self.open_batches()
            if b["expiry_date"] >= self.day.isoformat() and int(b["quantity_left"]) >= 3
        ]
        if not candidates:
            return
        batch = self.rng.choice(candidates)
        reason = self.rng.choices(list(WASTE_NOTES), [3, 2, 2, 1])[0]
        quantity = self.rng.randint(1, min(2, int(batch["quantity_left"])))
        ok("POST /api/wastage", self.rng.choice(["priya", "ramesh"]), body={
            "reason": reason, "batch_id": batch["id"], "quantity": quantity, "note": WASTE_NOTES[reason],
        })
        self.stats["wastage"] += 1

    def stock_count(self) -> None:
        batch = next(b for b in self.open_batches(self.items["Mohanthal"]["id"]) if int(b["quantity_left"]) >= 3)
        ok("POST /api/wastage", "owner", body={
            "reason": "count_difference", "batch_id": batch["id"],
            "counted": int(batch["quantity_left"]) - 2, "note": "Monthly count, two packs short",
        })
        self.stats["counts"] += 1

    def mark_discount(self) -> None:
        tomorrow = (self.day + timedelta(days=1)).isoformat()
        lots = [b for b in self.open_batches(self.items["Khaman Dhokla"]["id"]) if b["expiry_date"] == tomorrow]
        if lots:
            ok("PUT /api/batches/{id}/discount", "owner", path={"id": lots[-1]["id"]}, body={"discount_marked": True})

    # ---- complaints ----------------------------------------------------------------------------
    def complain(self, idx: int) -> None:
        spec = COMPLAINTS[idx]
        item = self.items[spec["item"]]
        body: dict[str, Any] = {
            "item_id": item["id"],
            "purchased_at": _dt(self.day, 12, 10).isoformat(),
            "description": spec["text"],
            "customer_name": spec["customer"],
            "customer_phone": spec["phone"],
        }
        open_lots = self.open_batches(item["id"])
        if spec["linked"] and open_lots:
            body["batch_id"] = open_lots[0]["id"]
        data = ok("POST /api/complaints", "priya", body=body)
        self.complaint_ids[idx] = (data["id"], data["version"])
        self.stats["complaints"] += 1

    def resolve(self, idx: int) -> None:
        complaint_id, version = self.complaint_ids[idx]
        ok("PUT /api/complaints/{id}", "owner", path={"id": complaint_id},
           body={"version": version, "status": "resolved", "resolution_note": COMPLAINTS[idx]["note"]})

    # ---- one day -------------------------------------------------------------------------------
    def run_day(self, idx: int, day: date) -> None:
        self.day = day
        self.last_day = idx == self.days - 1
        self.deliver(idx, day)
        self.write_off_expired()
        bills = self.rng.randint(30, 40) if day.weekday() >= 5 else self.rng.randint(15, 28)
        timeline: list[tuple[datetime, Callable[[], None]]] = [
            (_dt(day, 10) + timedelta(minutes=m), self.sell_bill)
            for m in sorted(self.rng.uniform(0, 590) for _ in range(bills))
        ]
        timeline.append((_dt(day, 15, 20), self.maybe_waste))
        if idx == self.slot(STOCK_COUNT_ON):
            timeline.append((_dt(day, 12, 30), self.stock_count))
        for planned, spec in COMPLAINTS.items():
            if self.slot(planned) == idx:
                timeline.append((_dt(day, 16), partial(self.complain, planned)))
            if spec["resolve_on"] is not None and self.resolve_slot(planned) == idx:
                timeline.append((_dt(day, 11), partial(self.resolve, planned)))
        if idx == self.slot(PAID_LATER_ON):
            timeline.append((_dt(day, 11, 30), self.mark_paid_later))
        if self.last_day:
            timeline = [pair for pair in timeline if pair[0] <= self.cutoff]
            # A planned end-of-day time that has passed stays. A future one moves to the cutoff. Both follow the last kept entry.
            floor = max((at + timedelta(seconds=1) for at, _ in timeline), default=self.cutoff)
            for planned, action in ((_dt(day, 20, 10), partial(self.close_out, "Jalebi")), (_dt(day, 20, 40), self.mark_discount)):
                timeline.append((max(min(planned, self.cutoff), floor), action))
        for at, action in sorted(timeline, key=lambda pair: pair[0]):
            set_clock(at)
            action()


def _rupees(paise: int) -> str:
    return f"Rs {paise / 100:,.0f}"


def summary(start: date, end: date, days: int) -> None:
    """Numbers read back through the API, as the owner."""
    week_start = end - timedelta(days=6)
    week = ok("GET /api/reports", "owner", query={"from": week_start.isoformat(), "to": end.isoformat()})["summary"]
    full = ok("GET /api/reports", "owner", query={"from": start.isoformat(), "to": end.isoformat()})["summary"]
    expiry = ok("GET /api/expiry", "owner")
    stock = ok("GET /api/stock", "owner")
    complaint_counts = ok("GET /api/complaints", "owner")["counts"]
    buys = ok("GET /api/purchases", "owner", query={"from": start.isoformat(), "to": end.isoformat()})
    active = [i for i in ok("GET /api/items", "owner")["items"] if i["active"] and not i.get("merged_into")]
    packs: Counter = Counter()
    for row in stock["stock"]:
        packs[row["item_id"]] += int(row["packs_left"])
    out = sorted(i["name"] for i in active if packs[i["id"]] == 0)
    unpaid = [p for p in buys["purchases"] if p["payment_status"] == "unpaid" and not p["deleted"]]

    print(f"Last 7 days ({week_start} to {end}): sales {_rupees(week['sales_paise'])} from {week['sale_count']} bills, "
          f"cost {_rupees(week['cogs_paise'])}, wastage {_rupees(week['wastage_paise'])}, "
          f"net profit {_rupees(week['net_profit_paise'])}, discounts {_rupees(week['discount_paise'])}")
    print(f"Full {days} days: sales {_rupees(full['sales_paise'])}, net profit {_rupees(full['net_profit_paise'])}")
    print(f"Expiry alerts: {expiry['counts']}")
    print(f"Stock low (includes out): {len(stock['low'])}; out of stock: {out or 'none'}")
    print(f"Complaints: {complaint_counts}")
    print(f"Unpaid buys: {len(unpaid)} worth {_rupees(buys['unpaid_total_paise'])}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed a pilot shop's history through the real handlers.")
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS,
                        help=f"days of history, ending today (7 to {PLAN_DAYS}, default {DEFAULT_DAYS})")
    args = parser.parse_args()
    if not 7 <= args.days <= PLAN_DAYS:
        parser.error(f"--days must be from 7 to {PLAN_DAYS}")
    logging.getLogger().setLevel(logging.WARNING)
    real_now = datetime.now(db.IST)
    for kind in (purchases.ENTITY, sales.ENTITY, wastage.ENTITY, complaints.ENTITY):
        if db.scan_all(kind, fields=("id",)):
            raise SystemExit("Transactions already exist. Run python -m scripts.clean_test_data --apply first.")
    items = {i["name"]: i for i in ok("GET /api/items", "owner")["items"]}
    vendors = {v["name"]: v for v in ok("GET /api/vendors", "owner")["vendors"]}
    missing = [n for n in ITEM_PLAN if n not in items] + [v for v in (SHREE, JALARAM, PATEL) if v not in vendors]
    if missing:
        raise SystemExit(f"Missing seed_demo entries, run python -m scripts.seed_demo first: {missing}")

    rng = random.Random(SEED)
    pilot = Pilot(
        rng=rng,
        items=items,
        vendor_ids={name: v["id"] for name, v in vendors.items()},
        cost_ratio={name: round(rng.uniform(0.62, 0.70), 2) for name in ITEM_PLAN},
        days=args.days,
        cutoff=real_now - timedelta(minutes=2),
    )
    today = real_now.date()
    start = today - timedelta(days=args.days - 1)
    db.now_iso = _sim_now_iso
    validate.datetime = _SimDatetime
    try:
        for idx in range(args.days):
            day = start + timedelta(days=idx)
            before = Counter(pilot.stats)
            pilot.run_day(idx, day)
            print(f"{day} {day:%a}: bills {pilot.stats['bills'] - before['bills']}, "
                  f"buys {pilot.stats['buys'] - before['buys']}, wastage {pilot.stats['wastage'] - before['wastage']}")
    finally:
        db.now_iso = REAL_NOW_ISO
        validate.datetime = REAL_DATETIME
    print(f"Totals: {dict(pilot.stats)}")
    summary(start, today, args.days)


if __name__ == "__main__":
    main()
