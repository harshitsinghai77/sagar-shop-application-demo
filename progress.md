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

## Milestones

| Milestone | Branch | Status | Notes |
| --- | --- | --- | --- |
| M0 Setup | `feature/m0-setup` | Done | Stack deployed once in us-east-1. Login code exists but auth is parked. |
| M1 Master data | `feature/m1-master-data` | In review | Items, vendors, audit history, Activity and Alerts pages. Not browser-tested: Active toggle, Activity, Alerts at phone width. |
| M2 Stock in | `feature/m2-buy-entry` | In progress | Backend done, reviewed, checks pass. Buy UI built; browser test partly done (a buy was created and marked paid), rest still to test. |
| M3 Stock out | `feature/m3-sell-entry` | Not started | |
| M4 Stock control | `feature/m4-stock-wastage` | Not started | |
| M5 Alerts and complaints | `feature/m5-expiry-complaints` | Not started | |
| M6 Audit | `feature/m6-audit` | Not started | |
| M7 Owner reports | `feature/m7-reports` | Not started | |
| M8 Polish | `feature/m8-polish` | Not started | Home dashboard, consistent look, realistic demo data. |

## Not deployed yet

The deployed stack has pre-review M1 code. Waiting for deploy: M1 review fixes, M2 routes, narrower IAM, DynamoDB timeouts. The `purchases` and `batches` tables were created with the CLI and must be imported into CDK before the next `cdk deploy`.

## Next session

1. Finish the M2 browser test: staff hides costs, vendor Purchases tab, delete a buy, plus the M1 leftovers. Fix what it finds.
2. Owner confirms the M2 defaults and the UI questions: can staff mark paid, should deleted buys be listable.
3. Pause for the owner's manual check, then M3 sell entry (write `docs/m3-sell-entry.md` first).

Test data left in AWS: buys `UITEST-1` (paid) and `UITEST-2` (unpaid).
