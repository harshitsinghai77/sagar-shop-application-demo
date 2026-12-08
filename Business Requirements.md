# Gujarati Sweets: Business Requirements and Progress Tracker

## 1. Purpose

A cloud-based shop management app for one Gujarati sweets and namkeen outlet. The staff record what comes in from vendors and what is sold. The owner sees stock, expiry, wastage, profit and loss, and analytics. The app should feel as easy as WhatsApp for non-technical staff.

## 2. Scope

**In scope (v1)**

- Single outlet, web app that works well on phones and on a shop computer
- Item master, buy entry, sell entry, stock view, stock count
- Expiry alerts, complaints, wastage and loss
- Vendors and paid/unpaid tracking
- Profit and loss, analytics, audit trail
- Username and password login, accounts created by the owner

**Out of scope (v1)**

- Multiple outlets and stock transfers
- In-house production, recipes, raw materials
- Rent, salaries, electricity, packaging, transport and other expenses
- Customer credit (udhaar)
- Barcode scanning
- WhatsApp or SMS notifications
- GST invoicing

## 3. Users and roles

| Capability | Owner | Staff |
| --- | --- | --- |
| Buy entry, sell entry, wastage, complaints | Yes | Yes |
| View expiry alerts and stock | Yes | Yes |
| Edit or fix entries (audited) | Yes | Yes |
| Change price at the time of sale | Yes | Yes |
| Add or edit items in the item master | Yes | No |
| See cost prices, profit and loss, analytics | Yes | No |
| Stock count | Yes | No |
| Create and manage user accounts | Yes | No |
| View audit trail | Yes | Yes (read only) |

There is no sign-up. The owner creates each account and shares the username and password. Every staff member has their own login so that the audit trail shows who did what.

## 4. Key concepts

- **Item:** A product in the master list, such as Kaju Katli, with a category and a default shelf life.
- **Pack size:** A sellable variant of an item (250 g, 500 g, 1 kg, 2 kg, 5 kg, or per piece). Each pack size has its own standard price and its own stock.
- **Batch:** One delivery line from a vendor, with its own arrival date and time, cost, and expiry date. The same item arriving twice on one day makes two batches.
- **Standard price vs charged price:** Each pack size has a standard selling price, and a sale can be made at a different price. Both are stored.

## 5. Functional requirements

### 5.1 Authentication and users

- **AUTH-1:** Login with username and password. No self sign-up.
- **AUTH-2:** The owner can create, deactivate, and reset passwords for staff accounts.
- **AUTH-3:** Role-based access as per the table in section 3.

### 5.2 Item master (owner only)

- **ITEM-1:** The owner adds items with name, category, pack sizes, standard price per pack size, and default shelf life in days.
- **ITEM-2:** Staff cannot add items. They select from the master list only.
- **ITEM-3:** Item fields in forms use a type-ahead dropdown, so the spelling is always the one from the master list.
- **ITEM-4:** When the owner adds a name similar to an existing one (for example Kaju Katli and Kaju Katali), the app warns and suggests the existing item.
- **ITEM-5:** The owner can edit, deactivate, and merge duplicate items without losing history.

### 5.3 Vendors

- **VEND-1:** The owner maintains a vendor list with a name and contact number. One main vendor is expected, with fallback vendors used when an item is unavailable.
- **VEND-2:** Each vendor's page shows purchase history, unpaid purchases, complaints, and wastage linked to its batches.

### 5.4 Buy entry (stock in)

- **BUY-1:** Record vendor, arrival date and time, and one or more lines of item, pack size, quantity, and cost per unit.
- **BUY-2:** Optional bill number.
- **BUY-3:** Payment type is pay on delivery or credit. Payment status is paid or unpaid, with an optional paid-on date added later.
- **BUY-4:** Each line creates a batch. The expiry date defaults to arrival date plus the item's shelf life and can be changed per batch.
- **BUY-5:** Entries can be made after the fact with an editable arrival date and time.

### 5.5 Sell entry (stock out)

- **SELL-1:** Staff build a sale by picking items and pack sizes with quantities, similar to a cart.
- **SELL-2:** The standard price is pre-filled and can be changed by anyone at the time of sale, for example to give a friend a lower price.
- **SELL-3:** Each sale line stores the standard price and the charged price, and the owner can see all discounted sales.
- **SELL-4:** Payment mode: cash, UPI, or card.
- **SELL-5:** Stock is deducted from the oldest batch first.
- **SELL-6:** Sales are entered as they happen, and a sale can also be entered later with an editable date and time. The actual entry time is always logged.
- **SELL-7:** A sale cannot take stock below zero without a clear warning.

### 5.6 Stock

- **STOCK-1:** Current stock is shown per item, per pack size, and per batch.
- **STOCK-2:** A low-stock indicator, with the threshold set per item by the owner.
- **STOCK-3:** Stock count (owner only): enter the physical count, and the app adjusts stock and records the difference as a loss with the reason "stock count difference".

### 5.7 Expiry alerts

- **EXP-1:** Alerts are shown inside the app to both owner and staff. There are no WhatsApp or SMS notifications.
- **EXP-2:** A first alert fires partway through a batch's shelf life (default about half, so day 5 of a 10-day item), and a second alert fires close to expiry. Thresholds are configurable per item.
- **EXP-3:** The dashboard has an "expiring soon" list sorted by urgency.
- **EXP-4:** Each alert has quick actions: mark for discount, or move to wastage.
- **EXP-5:** Expired batches stop appearing as sellable stock and prompt a wastage entry.

### 5.8 Complaints and feedback

- **COMP-1:** Log a complaint with item, date and time of purchase, issue description, and optional customer name and phone.
- **COMP-2:** The app shows the batches of that item that were on sale at that time, with arrival date and time and vendor, and links the complaint to the selected batch.
- **COMP-3:** Status is open or resolved, with a resolution note.
- **COMP-4:** The owner can view complaints per batch, per item, and per vendor.

### 5.9 Wastage and loss

- **WASTE-1:** Record item, batch, quantity, and reason: Dropped/damaged, Expired, Spoiled, Staff error, Customer return, Other.
- **WASTE-2:** Stock reduces immediately and the item is removed from sellable stock.
- **WASTE-3:** The loss is valued at the batch's cost price and appears as its own line in profit and loss.
- **WASTE-4:** Optional note and photo-free for v1, with the reason being mandatory.
- **WASTE-5:** A customer return is recorded as wastage with the reason "Customer return".

### 5.10 Profit and loss (owner only)

- **PL-1:** Net profit = sales (amount actually charged) − cost of goods (vendor purchase cost of items sold) − wastage loss.
- **PL-2:** Shown for a day, a week, and a month, and for a custom date range.
- **PL-3:** Discounts given (standard price minus charged price) are reported separately.
- **PL-4:** Rent, electricity, salaries and similar expenses are not included in v1.

### 5.11 Analytics (owner only)

- **AN-1:** Sales by day, week, and month.
- **AN-2:** Top and bottom selling items by week and by month.
- **AN-3:** Wastage trends, including which items and reasons cause the most loss.
- **AN-4:** Vendor quality: complaints and wastage per vendor.
- **AN-5:** Discount analysis.
- **AN-6 (later phase):** Seasonal analysis with festivals and weather overlaid on sales.

### 5.12 Audit trail

- **AUD-1:** Every create, edit, and delete is logged with who, when, and the old and new values.
- **AUD-2:** Nothing is permanently overwritten. Deleted entries are marked as deleted and remain in history.
- **AUD-3:** The history of any entry can be opened from that entry, and a global audit view lists all changes.
- **AUD-4:** Staff can fix their own and others' entries, and every fix is visible in the audit trail.

## 6. Non-functional requirements

- **NFR-1:** Works well on phones and on a desktop browser. Mobile-first layouts with large tap targets.
- **NFR-2:** Simple enough for a user who knows WhatsApp. The most common task, a sale, takes few taps.
- **NFR-3:** Hindi and English interface, with a toggle.
- **NFR-4:** Cloud hosted. Automatic daily backups are deferred for now (decision 8: no PITR, to avoid extra cost).
- **NFR-5:** Secure password storage, HTTPS only, and sessions that expire.
- **NFR-6:** Times are shown in IST.
- **NFR-7:** Pages load quickly on a normal mobile connection.

## 7. Assumptions and decisions log

Use this table to record decisions as they are made.

| # | Decision | Date | Decided by |
| --- | --- | --- | --- |
| 1 | Single outlet only. Other outlets will use a separate copy of the app. |  | Owner |
| 2 | Every sale is entered per sale, as it happens. Late entry allowed. |  | Owner |
| 3 | Staff may change the price at the counter. Discounts are reported to the owner. |  | Owner |
| 4 | Only the owner adds items to the master list. |  | Owner |
| 5 | Customer returns are treated as wastage. |  | Default |
| 6 | Customer credit is out of scope. |  | Owner |
| 7 | Weather and festival analytics deferred to a later phase. |  | Default |
| 8 | No DynamoDB point-in-time recovery (PITR) for now, to avoid extra cost. NFR-4 daily backups are deferred. | 2026-12-09 | Owner |
| 9 | DynamoDB uses one table per entity plus an append-only audit table, each with only a primary key. No global secondary indexes, because each one bills extra writes and storage. | 2026-12-09 | Owner |
| 10 | AWS region us-east-1 for lower cost. Can move later. | 2026-12-09 | Owner |
|  |  |  |  |

## 8. Open questions

- [ ] Exact pack sizes and starting price list from the owner
- [ ] List of vendors and their contact details
- [ ] Starting item list with categories and shelf lives
- [ ] Which staff accounts to create at launch
- [ ] Whether to set up a low-stock threshold for every item or only key items

## 9. Progress tracker

Tick the boxes as work is completed, and update the status and notes columns. Statuses: Not started, In progress, In review, Done.

### 9.1 Milestones

| Milestone | Modules | Branch | Owner | Status | Notes |
| --- | --- | --- | --- | --- | --- |
| M0 Setup | Repo, CI, hosting, database, login | `feature/m0-setup` |  | Not started |  |
| M1 Master data | Item master, pack sizes, vendors | `feature/m1-master-data` |  | Not started |  |
| M2 Stock in | Buy entry, batches, expiry dates | `feature/m2-buy-entry` |  | Not started |  |
| M3 Stock out | Sell entry, oldest-batch-first deduction | `feature/m3-sell-entry` |  | Not started |  |
| M4 Stock control | Stock view, stock count, wastage | `feature/m4-stock-wastage` |  | Not started |  |
| M5 Alerts and complaints | Expiry alerts, complaints | `feature/m5-expiry-complaints` |  | Not started |  |
| M6 Audit | Audit trail across all modules | `feature/m6-audit` |  | Not started |  |
| M7 Owner reports | Profit and loss, analytics | `feature/m7-reports` |  | Not started |  |
| M8 Polish | Hindi/English, mobile polish, backups, launch checks | `feature/m8-polish` |  | Not started |  |

### 9.2 Task checklist

**M0 Setup**

- [ ] Create repository and branch protection on `main`
- [ ] Set up development environment and CI
- [ ] Provision hosting and database
- [ ] Username and password login (AUTH-1)
- [ ] Owner and staff roles (AUTH-3)
- [ ] Owner creates and manages accounts (AUTH-2)

**M1 Master data**

- [ ] Item master with categories and pack sizes (ITEM-1)
- [ ] Owner-only item creation (ITEM-2)
- [ ] Type-ahead item dropdown (ITEM-3)
- [ ] Similar-name warning (ITEM-4)
- [ ] Edit, deactivate, and merge items (ITEM-5)
- [ ] Vendor list (VEND-1)

**M2 Stock in**

- [ ] Buy entry form (BUY-1, BUY-2)
- [ ] Payment type and paid/unpaid status (BUY-3)
- [ ] Batch creation with expiry date (BUY-4)
- [ ] Late entry with editable date and time (BUY-5)
- [ ] Vendor page with purchases and unpaid items (VEND-2)

**M3 Stock out**

- [ ] Cart-style sell entry (SELL-1)
- [ ] Editable price at the counter, with both prices stored (SELL-2, SELL-3)
- [ ] Payment modes (SELL-4)
- [ ] Oldest-batch-first deduction (SELL-5)
- [ ] Late entry with real entry time logged (SELL-6)
- [ ] Out-of-stock warning (SELL-7)

**M4 Stock control**

- [ ] Stock view per item, pack size, and batch (STOCK-1)
- [ ] Low-stock indicator (STOCK-2)
- [ ] Stock count, owner only (STOCK-3)
- [ ] Wastage entry with reasons (WASTE-1, WASTE-2)
- [ ] Loss valued at cost price (WASTE-3)

**M5 Alerts and complaints**

- [ ] Expiry alert rules and thresholds (EXP-2)
- [ ] In-app alert banner and expiring-soon list (EXP-1, EXP-3)
- [ ] Quick actions on alerts (EXP-4)
- [ ] Expired batches removed from sellable stock (EXP-5)
- [ ] Complaint entry linked to batch (COMP-1, COMP-2)
- [ ] Complaint status and views (COMP-3, COMP-4)

**M6 Audit**

- [ ] Log all creates, edits, and deletes (AUD-1)
- [ ] Soft delete only (AUD-2)
- [ ] Per-entry history and global audit view (AUD-3)
- [ ] Editing of entries by staff and owner (AUD-4)

**M7 Owner reports**

- [ ] Profit and loss (PL-1 to PL-4)
- [ ] Sales trends (AN-1)
- [ ] Top and bottom items (AN-2)
- [ ] Wastage trends (AN-3)
- [ ] Vendor quality and discount reports (AN-4, AN-5)

**M8 Polish**

- [ ] Hindi and English toggle (NFR-3)
- [ ] Mobile layout review on real phones (NFR-1, NFR-2)
- [ ] Daily automatic backups (NFR-4)
- [ ] Security review (NFR-5)
- [ ] Pilot at the shop with real staff and feedback

**Later phase**

- [ ] Seasonal and weather analytics (AN-6)

## 10. Working agreement: branches and reviews

- `main` is always deployable and protected. No direct commits.
- Each milestone has its own `feature/...` branch, and large milestones can be split into smaller branches such as `feature/m3-sell-entry-cart`.
- Open a pull request into `main` for each branch, and link the requirement IDs it covers (for example SELL-1 to SELL-3).
- A pull request is merged only after review and a check that the related boxes in section 9.2 are ticked.
- Update the milestone status in section 9.1 whenever a branch starts, goes into review, or merges.
- Bug fixes use `fix/...` branches, and urgent production fixes use `hotfix/...`.
- Anything that changes a requirement must be added to the decisions log in section 7.

## 11. Using this document with Kiro

Export this document as Markdown and place it in the repository, for example as `docs/requirements.md`. The requirement IDs (SELL-2, EXP-4 and so on) can be referenced in specs, tasks, commit messages, and pull requests. The progress tracker in section 9 can be copied into a `PROGRESS.md` file at the repository root if the team prefers to track progress in the repository as well.
