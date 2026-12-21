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
| M1 Master data | `feature/m1-master-data` | Done | Items, vendors, audit history, Activity and Alerts pages. Not browser-tested: Active toggle, Activity, Alerts at phone width. |
| M2 Stock in | `feature/m2-buy-entry` | Done | Merged to main. |
| M3 Stock out | `feature/m3-sell-entry` | Done | Merged to main. |
| M4 Stock control | `feature/m4-stock-wastage` | Done | Merged to main. |
| M5 Alerts and complaints | `feature/m5-expiry-complaints` | Done | Merged to main. |
| M6 Audit | none | Done in M1 to M5 | Transactional audit on every write, soft deletes, History tabs, Activity page. AUD-4 edit rights go into the M8 security review. |
| M7 Owner reports | `feature/m7-reports` | Done | Merged to main. |
| M8 Polish | `feature/m8-polish` | Done | Pilot demo data (21 days), phone layout fixes from a 390px check, security review, sign-in screen for deployed builds. Skipped: Hindi/English toggle, daily backups. |
| M9 Client feedback | `feature/m9-client-feedback` | In review | SELL-8 loose items by weight and custom pack weights (e.g. 1.2 kg), SELL-9 sell a loose item by ₹ amount, SELL-10 up to 8 open bills on the Sell page (memory only, no stock held). Backend checked with `scripts.check_loose` and the older check scripts. Not browser-tested yet. Loose items have no low-stock alert. |

## Deploy

`.\scripts\deploy.ps1` builds and verifies the Lambda zip, runs `cdk deploy`, builds the site, syncs it to S3 and invalidates CloudFront (`-SkipSite` for Lambda or infra only). Before the first deploy, the five tables made by hand (purchases, batches, sales, wastage, complaints) are emptied with `scripts.clean_test_data` and deleted, so CDK creates them; then reseed with `python -m scripts.seed_pilot --days 7`.

## Next session

1. M9: test locally, merge, then `.\scripts\deploy.ps1`. Release rule: the live Lambda must keep reading data that new code writes. Check scripts write to the live tables, so new record shapes break the old Lambda until the deploy (this happened with M9 loose batches).
2. Open: M2 defaults, can staff mark buys paid or delete buys, password policy (8 chars now), Kesar Peda item keep or delete.
3. Later: a local DynamoDB for development, a dev stack, separate AWS accounts, PITR on production.
