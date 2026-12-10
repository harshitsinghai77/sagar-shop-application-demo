# M3 Sell entry: spec and API contract

Requirements: SELL-1 to SELL-7, AUD-1, AUD-2. Branch: `feature/m3-sell-entry`. POC: core counter flow only.

## Decisions (owner can change)

- One sale = one customer bill: many lines, one payment mode (cash, UPI or card).
- Quantity is in packs of a pack size, like buys. The standard price per pack comes from the item's `pack_sizes[].price_paise`. The server looks it up; the client cannot set it.
- Anyone can change the charged price per pack (SELL-2). Both prices are stored (SELL-3). A line is discounted when `charged_price_paise < standard_price_paise`.
- Stock comes from the oldest batches first by `arrived_at`, among non-deleted batches with `quantity_left > 0` (SELL-5). Expiry is not checked here; expired stock is handled in M5.
- Selling more than is in stock is **blocked** with a clear message (SELL-7).
- Sales are not edited. A wrong sale is **voided** by the owner. The void is a soft delete that puts the packs back on the same batches.
- No customer details, no tax, no receipts.

## Data

### Table `gujarati-sweets-sales` (partition key `id`)

Same schema rules as every entity table: on-demand, deletion protection, RETAIN, no GSI, no PITR.

| Field | Notes |
| --- | --- |
| id | uuid hex |
| sold_at | UTC ISO, the real sale time. Defaults to now. Can be earlier for late entries (SELL-6). |
| sale_date | IST date of sold_at |
| payment_mode | `cash`, `upi` or `card` |
| lines | see below |
| total_paise | sum of line totals |
| discount_paise | sum over lines of (standard - charged) * quantity, only where charged is lower |
| deleted | void flag |
| version, created_at, created_by, updated_* | `created_at` is the real entry time and is always logged (SELL-6) |

Line: `{ line_no, item_id, item_name, pack_size, quantity, standard_price_paise, charged_price_paise, line_total_paise, allocations: [{ batch_id, quantity }] }`.

## Transactions

- Create: one `TransactWriteItems` through `db.save_with_audit(kind="SALE", ..., extra=[...])`: the sale Put, the two audit Puts (`SALE#<id>` and `DAY#<date>`), and one Update per batch used: `SET quantity_left = quantity_left - :q` with the condition `quantity_left >= :q AND deleted = false`.
- If two lines use the same batch, merge them into one Update for that batch (DynamoDB rejects two operations on one item in a transaction).
- At most **30 lines** and at most **90 batch updates** per sale (100 items per transaction).
- If a batch condition fails (someone else sold that stock at the same moment), return 409 "Stock changed while saving. Check the quantities and try again."
- Void: the sale Put with `deleted=true`, audit records, and for every allocation an Update `SET quantity_left = quantity_left + :q` with the condition `deleted = false`. Audit action `"void"`.

## API (signed-in users; owner and staff unless noted)

### `POST /api/sales`

```json
{
  "sold_at": "2026-12-10T06:30:00.000Z",
  "payment_mode": "upi",
  "lines": [
    { "item_id": "...", "pack_size": "500g", "quantity": 2, "charged_price_paise": 30000 }
  ]
}
```

- `sold_at` is optional (defaults to now). It must not be more than 10 minutes in the future or more than 7 days in the past.
- Each item must exist, be active and not merged. The pack size must be one of that item's pack sizes. Quantity 1 to 1,000. `charged_price_paise` is optional (defaults to the standard price), 0 to 1,00,00,000.
- Stock check before the transaction: read the item and pack size's batches oldest first and allocate. If there is not enough, return 409 with `"Only 3 packs of Kaju Katli 500g left."` and include `"stock": { "item_id": ..., "pack_size": ..., "packs_left": 3 }` in the error body.
- Response 201: the sale.

### `GET /api/sales?from=YYYY-MM-DD&to=YYYY-MM-DD&discounted=false&include_deleted=false`

- Default range: today (IST). Maximum range 366 days. Filtered scan on `sale_date`, newest first.
- Response 200: `{ "sales": [...], "totals": { "count": n, "total_paise": n, "discount_paise": n, "by_mode": { "cash": n, "upi": n, "card": n } } }`. Totals exclude voided sales.
- `discounted=true` returns only sales with `discount_paise > 0` (SELL-3, owner review).

### `GET /api/sales/{id}`

The sale.

### `DELETE /api/sales/{id}?version=N` (owner only)

Void, as above. Response 200 is the voided sale. A second void returns 409 "This sale was already voided."

### `GET /api/stock`

- Packs left per item and pack size, summed from non-deleted batches with `quantity_left > 0`, using a projected scan.
- Response 200: `{ "stock": [{ "item_id", "pack_size", "packs_left" }] }`. The sell screen uses it to show "N left" and to warn before saving. M4 will reuse it.

### History

`GET /api/history/sale/{id}` works like the other entities. Staff see sales with prices (sale prices are not cost prices).

## UI

New page **Sell**, placed **first** in the navigation and opened by default. It is the screen the counter uses all day, so it should be fast and look good on a phone.

- **Cart:**
  - Item type-ahead over active items.
  - Pack chips showing the price and "N left" from `/api/stock`. An item with no stock shows "Out of stock" and cannot be added.
  - Each cart line: item and pack, quantity stepper capped at packs left, price per pack (tap to change; when lower than standard, show the standard price struck through and a "Discount" tag), line total, remove.
  - Sticky footer: bill total, payment mode segmented control (Cash, UPI, Card; no default, must pick), big "Save sale" button.
  - "Sold at: Now" with a small "Change" link that opens a date and time picker for late entries (SELL-6).
  - After saving: a short success toast with the total, the cart clears, stock refreshes.
- **Today panel** (below the cart on a phone, beside it on desktop): today's total, count, and split by Cash, UPI and Card, then the list of today's sales (time, items, total, mode, Discount tag). A date picker shows another day.
- **Sale detail sheet:** lines with standard and charged prices, the entry time when it differs from the sale time ("Entered later at 18:40"), a History tab, and "Void sale" with confirmation for the owner only.
- **Owner filter:** a "Discounted" toggle on the list (SELL-3).
- Add `void` to History `ACTION_LABELS`, and show sale records as "Sale" on the Activity page.
