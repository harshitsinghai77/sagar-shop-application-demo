# M4 Stock control: spec and API contract

Requirements: STOCK-1 to STOCK-3, WASTE-1 to WASTE-5, AUD-1, AUD-2. Branch: `feature/m4-stock-wastage`. POC: core flow only.

## Decisions (owner can change)

- Stock is the sum of `quantity_left` over non-deleted batches (already served by `GET /api/stock`).
- Low stock (STOCK-2): an item is low when its total packs left, over all pack sizes, is at or below its `low_stock_threshold`. A threshold of 0 means no alert. Out of stock (0 packs) is always shown.
- Wastage is recorded **per batch**. Owner and staff can record it. The loss value (packs x batch `cost_paise`) is shown to the owner only.
- Stock count (STOCK-3, owner only) is a wastage entry with reason `count_difference`. The owner enters the counted packs for a batch. The difference (left minus counted) is the wasted quantity. A count can only be lower than or equal to the packs left; a higher count returns 400 "The count is higher than the stock. Enter a buy to add stock."
- Wastage is not edited. The owner can void a wrong entry, which puts the packs back on the batch (same pattern as voiding a sale).

## Data

### Table `gujarati-sweets-wastage` (partition key `id`)

Same settings as every entity table.

| Field | Notes |
| --- | --- |
| id | uuid hex |
| batch_id, item_id, item_name, pack_size | copied from the batch |
| vendor_id, vendor_name, purchase_id | copied from the batch, for vendor quality reports later |
| quantity | packs, at least 1 |
| reason | `damaged`, `expired`, `spoiled`, `staff_error`, `customer_return`, `other`, `count_difference` |
| note | optional, max 200 |
| cost_paise | per pack, from the batch |
| loss_paise | quantity x cost_paise |
| wasted_at, wasted_date | UTC ISO and IST date; defaults to now, can be up to 7 days earlier |
| deleted | void flag |
| version, created_*, updated_* | |

Labels for the UI: Dropped/damaged, Expired, Spoiled, Staff error, Customer return, Other, Stock count difference.

## Transactions

- Create: `db.save_with_audit(kind="WASTE", ...)` with one extra batch Update `SET quantity_left = quantity_left - :q` and the condition `quantity_left >= :q AND deleted = false`. The API checks the packs left first and returns 409 "Only N packs left in this batch." ("pack" when 1). If the transaction condition still fails (stock changed in between), 409 "Stock changed while saving. Check the quantities and try again." A stock count also requires `quantity_left` to still equal the value it was computed from.
- Void (owner): the wastage Put with `deleted=true`, audit records, and the batch Update `SET quantity_left = quantity_left + :q` with the condition `deleted = false`. Audit action `"void"`. Second void: 409 "This wastage entry was already voided."

## API (signed-in users; owner and staff unless noted)

### `POST /api/wastage`

```json
{ "batch_id": "...", "quantity": 2, "reason": "spoiled", "note": "", "wasted_at": "optional ISO" }
```

For a stock count (owner only): `{ "batch_id": "...", "reason": "count_difference", "counted": 7, "note": "" }`. The server works out `quantity = quantity_left - counted`. If that is 0, return 400 "The count matches the stock. Nothing to record."

- The batch must exist and not be deleted. Quantity 1 to the batch's `quantity_left`. A reason is required (WASTE-4). Staff sending `count_difference` gets 403.
- Response 201: the wastage entry (staff: no `cost_paise` or `loss_paise`).

### `GET /api/wastage?from=YYYY-MM-DD&to=YYYY-MM-DD&include_deleted=false`

- Default range: last 30 IST days. Filtered scan on `wasted_date`, newest first.
- Response 200: `{ "wastage": [...], "totals": { "count": n, "packs": n, "loss_paise": n (owner only), "by_reason": { "<reason>": packs } } }`. Totals exclude voided entries.

### `GET /api/wastage/{id}` and `DELETE /api/wastage/{id}?version=N` (owner only, void)

### `GET /api/stock` (extend the existing route)

Add one field per row: `{ item_id, pack_size, packs_left }` stays, and the response gains `"low": [item_id, ...]`, the items that are low or out of stock (active, not merged, threshold rule above). Items with no batches at all count as out of stock.

### History

`GET /api/history/waste/{id}`. Batch detail comes from the existing `GET /api/batches?item_id=&pack_size=`.

## UI

New page **Stock**, third in the navigation after Sell and Buy.

- **Top:** summary chips: total items in stock, low stock count, out of stock count. Search box and a filter: All, Low, Out of stock.
- **List (STOCK-1):** one card per active item: name, category, packs left per pack size as chips, and a "Low" (amber) or "Out" (red) badge. Tap to open the item's stock sheet.
- **Stock sheet:** for each pack size, its batches oldest first: arrival date, vendor, expiry date (red when expired, amber within 2 days), packs left of quantity, cost per pack (owner). Each batch has **Record wastage** and, for the owner, **Count**.
- **Record wastage sheet:** quantity stepper (max packs left), reason chips (required), optional note, "Wasted at: Now" with Change. Owner sees the loss value live. Save shows a toast.
- **Count sheet (owner):** "System says N packs. How many did you count?" with a number input; shows the difference and its loss value; Save records it.
- **Wastage tab** on the Stock page: recent wastage (date, item, pack, packs, reason, loss for owner), totals by reason, owner-only Void in the detail sheet with History.
- The Sell screen and Alerts page reuse the `low` list: Alerts shows low and out-of-stock items.
- History `ACTION_LABELS` already has `void`. Activity shows wastage records as "Wastage".
