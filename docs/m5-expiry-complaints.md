# M5 Expiry alerts and complaints: spec and API contract

Requirements: EXP-1 to EXP-5, COMP-1 to COMP-4, AUD-1, AUD-2. Branch: `feature/m5-expiry-complaints`. POC: core flow only.

## Decisions (owner can change)

- A batch's `expiry_date` is its **last sellable day** (IST). It is expired when today (IST) is after that date.
- Alert levels per open batch (non-deleted, `quantity_left > 0`), using the item's existing rules (`first_alert_pct`, `second_alert_days`):
  - `expired`: today > expiry_date.
  - `final`: days left (expiry_date - today) <= `second_alert_days`.
  - `first`: days since arrival (IST) >= round(shelf_life_days x first_alert_pct / 100), at least 1.
  - Otherwise no alert.
- Expired batches are **not sellable** (EXP-5): sales skip them, and `/api/stock` `packs_left` counts sellable packs only. They stay on the Stock page until wasted.
- "Mark for discount" (EXP-4) sets `discount_marked = true` on the batch. It is a hint for the counter (a "Discount" tag on Sell); prices are still set per sale. It can be cleared.
- "Move to wastage" (EXP-4) uses the existing `POST /api/wastage` with reason `expired` (or `spoiled`); no new backend.
- Complaints: owner and staff can log, view and resolve. Complaints are not deleted; a wrong one is resolved with a note.

## Data

### Batches (existing table): new optional field

`discount_marked` (bool, default absent = false).

**Never Put a batch from these routes**: sales and wastage change `quantity_left` with Updates, and a Put of a stale copy would undo them. Marking for discount is one `TransactWriteItems` with an **Update** `SET discount_marked = :v, version = version + 1` (condition `deleted = false`) plus the two audit Puts (`BATCH#<id>` and `DAY#<date>`, action `mark_discount` or `clear_discount`). Add a small helper in `db.py` if `save_with_audit` cannot do an Update.

### Table `gujarati-sweets-complaints` (partition key `id`)

Same settings as every entity table.

| Field | Notes |
| --- | --- |
| id | uuid hex |
| item_id, item_name | item must exist (may be inactive) |
| purchased_at, purchase_date | when the customer bought it (UTC ISO, IST date). Up to 60 days back, not in the future |
| description | required, max 500 |
| customer_name | optional, max 80 |
| customer_phone | optional, same phone rule as vendors |
| batch_id | optional; when set, must be a batch of this item. Copies `pack_size`, `vendor_id`, `vendor_name`, `batch_arrived_at` |
| status | `open` or `resolved` |
| resolution_note | required when resolved, max 500 |
| resolved_at, resolved_by | set when resolved |
| version, created_*, updated_* | |

Writes go through `db.save_with_audit(kind="COMPLAINT", ...)`. Audit actions: `create`, `update`, `resolve` (status open -> resolved), `reopen`.

## API (signed-in users; owner and staff)

### `GET /api/expiry`

- Response 200: `{ "alerts": [ { "batch_id", "item_id", "item_name", "pack_size", "vendor_name", "arrived_at", "expiry_date", "packs_left", "level", "days_left", "discount_marked" } ], "counts": { "expired": n, "final": n, "first": n } }`.
- Sorted by urgency: expired first, then final, then first; within a level by `expiry_date`, then `arrived_at`.
- `days_left` = expiry_date - today (negative when expired).

### `PUT /api/batches/{id}/discount`

- Body `{ "discount_marked": true }`. Response 200: the batch (cost removed for staff).

### `GET /api/stock` (change)

- `packs_left` excludes expired batches. Each row gains `expired_packs` (0 when none). The `low` rule uses sellable packs.

### Sales (change)

- `_allocate` skips batches whose `expiry_date` is before today (IST). The 409 "Only N packs" counts sellable packs only.

### `GET /api/complaints/batches?item_id=...&at=ISO`

- COMP-2: batches of the item that were on sale at that time: not deleted, `arrived_at <= at`, `expiry_date >= IST date of at`. Includes sold-out batches. Newest arrival first. Fields: `id, pack_size, arrived_at, expiry_date, vendor_id, vendor_name, quantity, quantity_left`.

### `POST /api/complaints`

```json
{ "item_id": "...", "purchased_at": "ISO", "description": "...", "customer_name": "", "customer_phone": "", "batch_id": "optional" }
```

Response 201: the complaint, `status: "open"`.

### `GET /api/complaints?status=open|resolved&item_id=&vendor_id=&batch_id=`

- No date range (POC; the table is small). Newest first. Response 200: `{ "complaints": [...], "counts": { "open": n, "resolved": n } }` (counts over the filtered set ignoring `status`).

### `GET /api/complaints/{id}`, `PUT /api/complaints/{id}`

- PUT body: `{ "version", "status", "resolution_note", "batch_id", "description", "customer_name", "customer_phone" }`; omitted fields keep their stored values.

### History

`GET /api/history/complaint/{id}` and `GET /api/history/batch/{id}`.

## UI

- **Alert banner (EXP-1):** a slim bar at the top of every page when there are expired or final-level alerts: "2 batches expired, 3 expiring soon. Review" linking to Alerts. Red when anything is expired, amber otherwise. Hidden when there are none. Reload with stock.
- **Alerts page (EXP-3):** "Expiring soon" list replaces the placeholder, sorted as the API returns. Each row: item and pack, vendor, expiry date with "Expired 1 day ago" / "Expires tomorrow" / "3 days left", packs left, level badge (Expired red, Final amber, Early zinc), Discount tag when marked. Quick actions: **Mark for discount** / **Clear discount**, and **Move to wastage** (opens the existing Record wastage sheet with reason preselected: `expired` for expired batches, otherwise `spoiled`, quantity = packs left). The low-stock section stays.
- **Stock page:** expired batches show an "Expired, not sellable" tag and a Move to wastage button; item cards show expired packs separately ("2 expired").
- **Sell page:** pack chips use sellable packs; a pack with a discount-marked batch shows a small "Discount" tag.
- **Complaints page (new, nav after Stock):**
  - Open / Resolved segmented filter with counts, plus filters by item and vendor (owner view by batch is from the batch link).
  - Row: date, item, short description, customer name, vendor, status badge.
  - "New complaint" sheet: item type-ahead, purchase date and time (default now), description, optional customer name and phone, then "Which batch?" listing `/api/complaints/batches` results (arrival date, vendor, expiry) as selectable cards, with "Not sure" allowed.
  - Detail sheet: all fields, linked batch with vendor, Resolve with a required note (or Reopen), History tab.
  - Stock sheet batch rows show "N complaints" linking to the filtered list (COMP-4).
- History `ACTION_LABELS`: `mark_discount`, `clear_discount`, `resolve`, `reopen`. Activity shows "Complaint" and "Batch".
