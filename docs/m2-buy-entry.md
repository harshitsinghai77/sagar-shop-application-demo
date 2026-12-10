# M2 Buy entry: spec and API contract

Requirements: BUY-1 to BUY-5, VEND-2, AUD-1, AUD-2, AUD-4. Branch: `feature/m2-buy-entry`.

## Decisions (owner can change)

- Stock is counted in **packs** of a pack size (for example 20 boxes of 500 g).
- Cost is entered **per pack** in paise.
- One buy entry = one vendor bill: one vendor, many lines.
- Staff record buys and type the cost, but API responses to staff **omit cost fields** (`cost_paise`, `line_total_paise`, `total_paise`). Only the owner sees cost prices (section 3 of the requirements).
- A buy cannot be line-edited after it is saved. To fix a wrong line: delete the buy (soft delete, allowed only while none of its stock has been used) and enter it again. Header fields (bill number, payment) can be edited at any time.

## Data

### Table `gujarati-sweets-purchases` (partition key `id`)

| Field | Type | Notes |
| --- | --- | --- |
| id | string | uuid hex |
| vendor_id, vendor_name | string | name copied at save time |
| arrived_at | string | UTC ISO, the real arrival time (BUY-5, can be earlier than entry time) |
| arrival_date | string | IST date `YYYY-MM-DD` of arrived_at |
| bill_number | string | optional, max 40 |
| payment_type | `on_delivery` or `credit` | BUY-3 |
| payment_status | `paid` or `unpaid` | |
| paid_on | string or null | IST date, required when paid |
| lines | list | see below |
| total_paise | int | sum of line totals |
| deleted | bool | soft delete (AUD-2) |
| version, created_*, updated_* | | as in items |

Line: `{ line_no, item_id, item_name, pack_size, quantity, cost_paise, line_total_paise, expiry_date, batch_id }`.

### Table `gujarati-sweets-batches` (partition key `id`)

Owner decision: every entity table has the same schema, partition key `id` only, one entity per table. Finding an item and pack size's batches oldest first (SELL-5) is a scan with a filter, then a sort by `arrived_at` in code. That is fine for a few thousand batches; archive sold-out batches if it grows.

| Field | Notes |
| --- | --- |
| id | uuid hex |
| item_id, item_name, pack_size | |
| purchase_id, line_no, vendor_id, vendor_name | links back for complaints and vendor quality later |
| arrived_at, expiry_date | expiry is an IST date |
| quantity, quantity_left | packs; M3 decrements quantity_left with a condition so it never goes below 0 |
| cost_paise | per pack |
| deleted | soft delete |
| version | |

Expiry default (BUY-4): IST date of `arrived_at` plus the item's `shelf_life_days`. A line can send its own `expiry_date`, which must not be before the arrival date.

## Transactions

- Create: one `TransactWriteItems` with the purchase Put, the two audit Puts (`PURCHASE#<id>` and `DAY#<date>`), and one Put per batch with `attribute_not_exists(id)`. Use `db.save_with_audit(..., extra=[...])`. At most **40 lines** per buy (DynamoDB allows 100 items per transaction).
- Delete: purchase updated with `deleted=true`, plus audit records, plus for every batch an Update that sets `deleted=true, quantity_left=0` with the condition `quantity_left = quantity AND deleted = false`. If any batch was already used, the transaction fails and the API returns 409 "Some of this stock was already sold or wasted, so this buy can't be deleted."
- Header and payment edits: save_with_audit on the purchase only, with a version check.

## API (all routes need a signed-in user; owner and staff unless noted)

### `POST /api/purchases`

Body:
```json
{
  "vendor_id": "…",
  "arrived_at": "2026-12-09T03:30:00.000Z",
  "bill_number": "A-1021",
  "payment_type": "credit",
  "payment_status": "unpaid",
  "paid_on": null,
  "lines": [
    { "item_id": "…", "pack_size": "500g", "quantity": 20, "cost_paise": 42000, "expiry_date": "2026-12-19" }
  ]
}
```
- `arrived_at` is optional (defaults to now). It must not be more than 10 minutes in the future or more than 60 days in the past.
- The vendor must exist and be active. Each item must exist, be active and not merged, and the pack size must be one of that item's pack sizes. Quantity 1 to 10,000. Cost 1 to 1,00,00,000 paise.
- `paid_on` is required when `payment_status = "paid"` (defaults to the arrival IST date if missing), and must be null when unpaid.
- Response 201: the purchase (cost fields removed for staff), plus `"batches": [...]`.

### `GET /api/purchases?from=YYYY-MM-DD&to=YYYY-MM-DD&vendor_id=…&include_deleted=false`

- Default range: the last 30 IST days. Maximum range 366 days.
- Response 200: `{ "purchases": [...], "unpaid_total_paise": <int, owner only> }`, newest arrival first.
- Shortcut allowed: scan with a filter on `arrival_date`, because the table is small.

### `GET /api/purchases/{id}`

- Response 200: the purchase with `"batches": [...]`, each batch showing `quantity_left` and `expiry_date`.

### `PUT /api/purchases/{id}`

- Body: `{ "version": 3, "bill_number": "…", "payment_type": "…", "payment_status": "…", "paid_on": "…" }`. It edits only header and payment fields (BUY-3, AUD-4).
- Audit action is `"mark_paid"` when status goes from unpaid to paid, otherwise `"update"`.

### `DELETE /api/purchases/{id}?version=3`

- Soft delete as described above. Audit action `"delete"`. Response 200 is the deleted purchase.

### `GET /api/batches?item_id=…&pack_size=…`

- Returns non-deleted batches with `quantity_left > 0`, oldest first (cost removed for staff). Implemented as a filtered scan sorted by `arrived_at`.
- Without filters, it returns all of them. M4 (stock view) and M5 (expiry alerts) will use this.

### History

`GET /api/history/purchase/{id}` works like items and vendors.

## UI

New page **Buy**, placed second in the navigation after Items:
- **List:** recent buys showing arrival date and time, vendor, item count, total (owner only), an Unpaid badge, and a filter for All, Unpaid or this vendor.
- **"New buy" sheet:**
  - Vendor type-ahead, with the main vendor preselected.
  - Arrival date and time, defaulting to now and editable (BUY-5).
  - Optional bill number.
  - Payment type as a segmented control (Pay on delivery or Credit).
  - Paid toggle with a paid-on date.
- **Lines** (as many as needed, with "Add line"):
  - Item type-ahead over active items.
  - Pack size picker limited to that item's pack sizes, as tappable chips.
  - Quantity stepper.
  - Cost per pack in rupees.
  - Expiry date, shown and editable, defaulting to arrival plus shelf life.
  - Line total, and a bill total at the bottom.
- **Detail sheet:**
  - The lines, with each batch's expiry and packs left.
  - "Mark paid" with a date.
  - Edit the bill number.
  - A History tab.
  - "Delete buy", with confirmation, shown only while no stock is used.
- **Vendor sheet (VEND-2):** a "Purchases" tab listing that vendor's buys, with an unpaid total for the owner.
