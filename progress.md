# Progress

Milestones follow section 9 of `Business Requirements.md`. Update the status in each PR that changes it.

Statuses: Not started, In progress, In review, Done.

Stage: POC for client feedback. Core flow per feature, polished UI, no extras.

## Decisions log (technical)

| Date | Decision |
| --- | --- |
| 2026-12-08 | AWS region us-east-1, chosen over ap-south-1 and ap-south-2 for lower cost. Owner may move regions later. |
| 2026-12-08 | One environment, treated as production. HTTP API with Cognito JWT authorizer. One `api` Lambda, Python 3.15, arm64, no VPC. |
| 2026-12-08 | No AWS Lambda Powertools. Standard library `logging`. |
| 2026-12-08 | CloudFront with default cloudfront.net domain for now. |
| 2026-12-09 | No DynamoDB PITR for now (extra cost). NFR-4 backups deferred. |
| 2026-12-09 | DynamoDB: one table per entity, all keyed by `id`, plus an append-only audit table. No GSI. Old single table `gujarati-sweets-shop` deleted. |
| 2026-12-09 | Every write puts the entity and its audit records in one transaction, with a ClientRequestToken so retries are safe. |
| 2026-12-09 | UI: Tailwind CSS with small in-house components. Forms defined in `frontend/src/forms/*.json`. State in `lib/state.js`, no Redux, no browser storage. |
| 2026-12-09 | `/api/*` is served through CloudFront on the same origin as the site, so the browser needs no CORS. |
| 2026-12-09 | Auth parked for the POC. Local server acts as a dev user with an Owner/Staff switch. |
| 2026-12-09 | M2 defaults (not yet confirmed by owner): stock in packs, cost per pack, one buy per vendor bill, lines fixed after save, delete only while no stock used. Staff never see cost in saved data. |
| 2026-12-10 | Reports scan full tables (filters cut response size, not read cost). Owner decision: keep it until the bill shows it matters (about 50 sales and 50 refreshes a day is cents a month). Fix then: a daily summary table keyed by IST date. |

## Milestones

| Milestone | Branch | Status | Notes |
| --- | --- | --- | --- |
| M0 Setup | `feature/m0-setup` | Done | Stack deployed once in us-east-1. Login code exists but auth is parked. |
| M1 Master data | `feature/m1-master-data` | Done | Items, vendors, audit history, Activity and Alerts pages. Not browser-tested: Active toggle, Activity, Alerts at phone width. |
| M2 Stock in | `feature/m2-buy-entry` | Done | Merged to main. |
| M3 Stock out | `feature/m3-sell-entry` | Done | Merged to main. |
| M4 Stock control | `feature/m4-stock-wastage` | Done | Merged to main. |
| M5 Alerts and complaints | `feature/m5-expiry-complaints` | Done | Merged to main. |
| M6 Audit | none | Done in M1 to M5 | Transactional audit on every write, soft deletes, History tabs, Activity page. AUD-4 edit rights go into the M8 security review. |
| M7 Owner reports | `feature/m7-reports` | In review | Owner Home dashboard and Reports (P&L, trends, top/bottom items, wastage, vendors, discounts). Checks pass. UI not browser-tested. |
| M8 Polish | `feature/m8-polish` | Not started | Owner decision: security review (incl. Cognito login back on), phone layout check, demo data for the pilot. Skipped: Hindi/English toggle (NFR-3), daily backups (NFR-4); all data stays in DynamoDB. |

## Not deployed yet

The deployed stack has pre-review M1 code. Waiting for deploy: M1 review fixes, M2 to M5 routes, narrower IAM, DynamoDB timeouts. The `purchases`, `batches`, `sales`, `wastage` and `complaints` tables were created with the CLI and must be imported into CDK before the next `cdk deploy`.

## Next session

1. Owner reviews M7; merge.
2. M8: demo data seed (remove check leftovers such as "Check Reports fa2819"), phone layout check with frontend-ui-agent, security review with login back on.
3. Open: M2 defaults, can staff mark buys paid, should staff see the discount amount.

Python code review is paused to save tokens. If turned back on, pass it only `git diff main...HEAD -- backend infra`.
