# M7 Owner reports and dashboard: spec and API contract

Requirements: PL-1 to PL-4, AN-1 to AN-5, EXP-3. Branch: `feature/m7-reports`. POC: one report endpoint, one Reports page, one owner Home dashboard. No new table.

## Decisions (owner can change)

- All reports are **owner only** (403 for staff).
- Net profit (PL-1) = sales charged - cost of goods sold - wastage loss. No rent, salaries or other expenses (PL-4).
- Cost of goods sold: for each sale line allocation `{batch_id, quantity}`, quantity x that batch's `cost_paise`. The report reads the batches it needs in one scan (including deleted ones) and joins in code.
- Voided sales and voided wastage are excluded. Dates are IST.
- Range: `from` and `to` IST dates, at most 366 days. Presets in the UI: Today, This week (Mon to today), This month, Custom (PL-2).
- shortcut: reports scan the sales, wastage, complaints and batches tables in the range on every call; fine for one shop's POC, add daily summary records if it gets slow.

## API

### `GET /api/reports?from=YYYY-MM-DD&to=YYYY-MM-DD` (owner only)

Default: today. Response 200:

```json
{
  "from": "2026-12-01", "to": "2026-12-10",
  "summary": {
    "sales_paise": 0, "cogs_paise": 0, "gross_profit_paise": 0,
    "wastage_paise": 0, "net_profit_paise": 0,
    "discount_paise": 0, "sale_count": 0, "packs_sold": 0
  },
  "by_day": [ { "date": "2026-12-01", "sales_paise": 0, "cogs_paise": 0, "wastage_paise": 0, "net_profit_paise": 0, "discount_paise": 0, "sale_count": 0 } ],
  "by_mode": { "cash": 0, "upi": 0, "card": 0 },
  "items": [ { "item_id": "", "item_name": "", "packs_sold": 0, "sales_paise": 0, "cogs_paise": 0, "profit_paise": 0, "discount_paise": 0, "wastage_packs": 0, "wastage_paise": 0 } ],
  "wastage_by_reason": { "<reason>": { "packs": 0, "loss_paise": 0 } },
  "vendors": [ { "vendor_id": "", "vendor_name": "", "packs_bought": 0, "wastage_packs": 0, "wastage_paise": 0, "wastage_pct": 0.0, "complaints": 0 } ],
  "discounts": { "count": 0, "total_paise": 0, "by_item": [ { "item_id": "", "item_name": "", "lines": 0, "discount_paise": 0 } ] }
}
```

- `by_day` has one row per date in the range, zeros included (for the chart).
- `items` covers every item sold or wasted in the range, sorted by `sales_paise` descending. The UI shows the top 5 and bottom 5 (AN-2).
- `vendors`: `packs_bought` from batches that arrived in the range; wastage and complaints in the range linked to that vendor (AN-4). `wastage_pct` = wastage_packs / packs_bought x 100, rounded to 1 decimal, 0 when nothing bought.
- `discounts.by_item` sorted by `discount_paise` descending (AN-5, PL-3).
- `wastage_pct` is the only float in the API; it is a display ratio, not money.

## UI

### Home (new, owner only, first in nav for the owner; staff still land on Sell)

`#/home`. A clean dashboard:
- **Today cards:** Sales, Net profit, Sales count, Discounts given (from `/api/reports` today).
- **Needs attention:** expired and expiring-soon count (`/api/expiry`), low and out-of-stock count (`/api/stock`), unpaid to vendors (`/api/purchases` `unpaid_total_paise`), open complaints (`/api/complaints` counts). Each card links to its page.
- **Expiring soon (EXP-3):** the top 5 alerts from `/api/expiry`, with a "See all" link to Alerts.
- **This week:** a small bar chart of daily sales for the last 7 days (from `/api/reports` with from = today - 6).

### Reports (new, owner only, nav after Activity; hidden from staff)

`#/reports`. Preset segmented control (Today, This week, This month, Custom with two date inputs). Sections:
- **Profit and loss:** Sales, minus Cost of goods, = Gross profit, minus Wastage, = Net profit, and Discounts given shown separately (PL-1, PL-3). Big net profit number, green or red.
- **Sales trend:** bar chart of `by_day` sales (AN-1), with Cash, UPI and Card totals.
- **Top and bottom items:** two short lists (packs sold, sales, profit) (AN-2).
- **Wastage:** by reason (packs and loss) and the top 5 items by wastage loss (AN-3).
- **Vendors:** table of packs bought, wastage %, complaints (AN-4).
- **Discounts:** count, total, and top items by discount (AN-5).

Charts: plain divs or inline SVG with Tailwind; **no chart library**. Money as rupees with Indian grouping (existing format helpers). Works at 390px.
