# M9 client feedback: loose weight, sell by amount, several open bills

Temporary design note. Delete this file in the last commit of `feature/m9-client-feedback`, before the PR is merged, so it never reaches `main`.

Status: design only. No code yet. Open questions for the owner are at the end.

## The three requests

1. **Loose weight (SELL-8).** Some sweets are not sold in fixed 250g, 500g or 1kg packs. The counter needs to sell any weight, such as 1.2 kg or 0.75 kg. Packed items must look and work as they do today.
2. **Sell by amount (SELL-9).** A customer often says "₹100 of kaju katli". The counter types ₹100 and the app fills in the weight.
3. **Several open bills (SELL-10).** Customers arrive together and order at the same time, with no queue. The counter needs 5 to 8 bills open at once and must be able to switch between them.

## How it works today

- An item has a list of pack sizes, each with a price: `pack_sizes: [{size: "250g", price_paise}]`. Allowed sizes are `250g, 500g, 1kg, 2kg, 5kg, piece` (`backend/items.py`).
- A buy creates one batch per line. A batch is one pack size, and `quantity` and `quantity_left` count whole packs (`backend/purchases.py`).
- A sale line is `item + pack_size + quantity (packs)`. The backend takes packs from the oldest sellable batch first, with a conditional decrement in the same transaction as the sale and its audit rows (`backend/sales.py`).
- The Sell page has one cart (`frontend/src/components/SaleCart.jsx`, local `useState`).
- The backend is stateless. Two phones can already bill at the same time without corrupting stock. If stock runs out between them, the second save gets "Only N pack(s) of X left."

So requests 1 and 2 change the data model. Request 3 is a frontend change only.

## 1. Loose weight

### Options

| Option | What it means | Verdict |
|---|---|---|
| A. New `loose` pack size, stock in grams | An item can also be sold loose at a price per kg. Loose stock is bought by weight and stored as whole grams. Packed stock stays in packs. | **Recommended.** Packed items are unchanged. No data migration. |
| B. Move every item to grams | Packs become a weight preset. | Rejected. Migrates all items, batches, sales and reports for no gain to the packed items. |
| C. Weight on a sale line with no stock tracking | Type any weight, stock is not reduced. | Rejected. Stock, wastage and expiry would be wrong for loose items. |
| D. Sell loose from an opened pack | A 1kg pack is opened and sold by weight. | Not now. Needs pack-to-grams conversion. Ask the owner if it happens often. |

### Owner answers (decided)

- Only some items are loose, such as certain barfi and rasmalai. They are marked when the item is registered.
- A pack is never opened and sold loose, so option D is not needed.
- Tray sweets sold by count (a tray of 10 pieces) use the existing `piece` pack size. No change.
- ₹ entry is for loose items only. 8 open bills is enough.
- The weight for an amount is exact to 1 g, rounded down. The shopkeeper uses judgement at the scale.

### Design (option A)

- **Item.** A loose item has `sold_loose: true` and `price_per_kg_paise` (₹800/kg is `80000`), and no `pack_sizes`. A loose item is sold by weight only. A packed item is unchanged: `sold_loose` is absent or false and it has `pack_sizes` as today. Internally its batches and sale lines use `pack_size: "loose"`, so the existing batch, allocation and stock code keys on `(item_id, "loose")`.
- **Buy.** A `loose` buy line takes weight in kg in the form (for example 5 or 2.5). The API stores whole grams: `quantity: 5000, quantity_left: 5000`. Cost is per kg: `cost_per_kg_paise`. Packed lines are unchanged.
- **Batch.** A loose batch looks like a packed batch with `pack_size: "loose"`. Its `quantity` and `quantity_left` are grams. No new table.
- **Sale line.** `pack_size: "loose"`, `quantity` = grams (integer, 1 to 50,000). Price: `line_total_paise = round_half_up(grams * price_per_kg_paise / 1000)`, using integer maths only. The oldest-batch-first allocation and the conditional decrement run on grams the same way they run on packs.
- **Charged price.** Today the counter can override the price per pack. For loose, the override is on the price per kg. Discount = `(standard per kg - charged per kg) * grams / 1000`, rounded half up.
- **Wastage and stock count.** For loose batches the quantity is grams. The form takes kg or g.
- **Display.** Packed stock shows packs. Loose stock shows kg with up to 3 decimals, such as "3.25 kg". Quantities under 1 kg show grams, such as "750 g".
- **Reports.** Money totals are unchanged (paise). Quantity totals for loose items show kg. Packs and kg are never added together.
- **Validation.** Weight in the UI accepts `1.2`, `0.75`, `.250` (kg) and turns it into whole grams. The API only accepts integer grams. More than 3 decimals is rejected.

### Sale UI for a loose item

- Tapping a loose item adds a loose line straight away, showing the price per kg. It has no pack choice.
- Picking it opens a weight field in kg with quick chips: 100 g, 250 g, 500 g, 1 kg.
- The line shows the weight, the price per kg and the line total.

## 1b. Custom pack weights for packed items (SELL-8)

Owner: some packed items come in packs that are not 250g, 500g or 1kg, such as 1.2 kg, 1.5 kg or 0.75 kg.

- When the owner registers a packed item, each pack size is either one of the fixed choices (`250g`, `500g`, `1kg`, `2kg`, `5kg`, `piece`) or a custom weight typed as a number in kg (numeric only, more than 0, at most 50, up to 3 decimals).
- The API takes the custom weight as integer grams (`weight_g`) and stores a normalised `size` label: whole kg as `"2kg"`, 1 kg or more as kg without trailing zeros (`"1.2kg"`, `"1.25kg"`), under 1 kg as grams (`"750g"`). A custom 1 kg is stored as `"1kg"`, the same as the fixed choice. Duplicate sizes on one item are rejected.
- It is still a pack: stock, buys and sales count whole packs at a price per pack. Batches and sale lines key on the `size` label as today, so there is no migration.
- Pack sizes sort by weight, with `piece` last.

## 2. Sell by amount

- **Scope.** Loose items only (owner confirmed). For a packed item, ₹100 cannot be split into packs. The counter picks the pack as today.
- **UI.** The loose line has two linked fields, weight (kg) and amount (₹). Typing one fills the other. A chip row offers ₹50, ₹100, ₹200, ₹500.
- **What the customer pays.** When the counter types an amount, the customer pays exactly that amount, and the weight is calculated: `grams = floor(amount_paise * 1000 / price_per_kg_paise)`. Rounding down means the shop never gives more than it charges for.
- **API.** A loose line sends either `quantity` (grams) or `amount_paise`, never both. With `amount_paise`, the backend calculates the grams itself, and `line_total_paise = amount_paise`. The backend is the authority. The UI calculation is only a preview.
- **Real scales.** The scale will rarely show the exact weight. The counter puts roughly the shown weight on the scale and charges the amount. The small gap shows up in the next stock count, which already records differences as wastage (`count_difference`).

Example: kaju katli loose at ₹800/kg, customer asks for ₹100. `100 * 1000 / 800 = 125 g`. The line shows "125 g, ₹100".

## 3. Several open bills

### Options

| Option | What it means | Verdict |
|---|---|---|
| A. Bill tabs on one device, held in memory | Up to 8 draft bills on the Sell page. Switch with one tap. Save one, the rest stay open. | **Recommended.** Frontend only. No backend change, no new table, no cost. |
| B. Draft bills saved on the server | New drafts table. Bills survive a reload and can move between phones. | Not now. New table, new routes, cleanup of abandoned drafts. Revisit if reload loss is a real problem. |
| C. More phones | Each staff member bills on their own phone. | Already works. Use it alongside A. |
| D. Reserve stock while a bill is open | Packs are held when added to a draft. | Rejected. Abandoned drafts would lock stock. The save-time check is enough. |

### Design (option A)

- **State.** A small store in `frontend/src/lib/` built on `createStore` from `state.js`. It holds `bills: [{id, label, lines, payment_mode, sold_at}]` and `activeId`. Memory only, as the project rules require. No `localStorage` or `sessionStorage`.
- **Limit.** 8 open bills. The "New bill" button is disabled at 8 with the hint "Save or discard a bill first."
- **Bill strip (phone).** A row of chips at the top of Sell, scrolling sideways: `[Bill 1 · ₹240] [Bill 2 · ₹90] [Bill 3 · empty] [+ New]`. The active bill is highlighted. Chips are large enough to tap.
- **Bill strip (desktop).** The same chips in one row above the cart. No separate layout.
- **Label.** Each bill can have an optional short label, such as a name or "red bag", so the counter knows whose bill it is. Without a label it shows "Bill N". Numbers are reused after a bill is saved.
- **Saving.** Saving posts one sale through the existing `POST /api/sales`, then closes that bill and opens the next open bill. The other bills stay as they are.
- **Discard.** A bill with lines asks "Discard Bill 2 (₹240)?". An empty bill closes without a prompt.
- **Stock hints.** The "N left" shown in a bill subtracts what the other open bills on this device already hold for the same item and pack size. The counter sees early that the last packs are already in another bill. The server check at save stays the final authority.
- **Leaving the page.** Moving between pages in the app keeps the bills, because they live in the store. A browser reload or closing the tab loses them, because tokens and state are in memory. A `beforeunload` prompt warns: "You have 3 open bills."
- **Sign out.** Signing out clears the open bills, so the next user does not see them.

## Change list for the coder agents

**python-coder-agent (backend):**
- `backend/items.py`: `sold_loose` flag with `price_per_kg_paise` (1 to `MAX_PRICE_PAISE`), no `pack_sizes` for loose items. The flag cannot change once the item has batches.
- `backend/purchases.py`: loose buy lines in grams with `cost_per_kg_paise`.
- `backend/sales.py`: loose lines in grams, or `amount_paise`. Integer price maths with half-up rounding. Allocation is unchanged apart from the unit.
- `backend/wastage.py` and the stock count: grams for loose batches.
- `backend/reports.py`: keep loose quantities apart from pack counts.
- No change to `backend/db.py` or the transaction and audit path. No infra change.
- One throwaway check script per behaviour, under `scripts/`.

**react-coder-agent (frontend):**
- Items form: a "Sold loose (by weight)" toggle. On: one price per kg field. Off: pack sizes as today.
- Buy sheet: weight in kg for loose lines.
- Sale cart: loose line with linked weight and amount fields and the chips.
- Stock, wastage, count, alerts and reports: show kg or g for loose batches.
- Sell page: the bill strip and the open-bills store.

Suggested order: backend loose weight and amount first, then the frontend loose UI, then the bill strip. The bill strip does not depend on the backend, so it can run in parallel.

## Open question

- None. Losing open bills on a reload is accepted by the owner.
