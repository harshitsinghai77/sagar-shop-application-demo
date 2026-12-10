# Progress

Milestones follow section 9 of `Business Requirements.md`. Update the status in each PR that changes it.

Statuses: Not started, In progress, In review, Done.

## Decisions log (technical)

| Date | Decision |
| --- | --- |
| 2026-12-08 | AWS region us-east-1, chosen over ap-south-1 and ap-south-2 for lower cost. Owner may move regions later. |
| 2026-12-08 | One environment, treated as production. HTTP API with Cognito JWT authorizer. One `api` Lambda, Python 3.15, arm64, no VPC. |
| 2026-12-08 | No AWS Lambda Powertools. Standard library `logging`. |
| 2026-12-08 | CloudFront with default cloudfront.net domain for now. |
| 2026-12-09 | No DynamoDB PITR for now (extra cost). NFR-4 backups deferred. |
| 2026-12-09 | DynamoDB: one table per entity plus an append-only audit table. No GSI (GSIs bill extra writes and storage). Old single table `gujarati-sweets-shop` deleted. |
| 2026-12-09 | UI: Tailwind CSS with small in-house components, no extra component library. |
| 2026-12-09 | `/api/*` is served through CloudFront on the same origin as the site, so the browser needs no CORS. |

## Milestones

| Milestone | Branch | Status | Notes |
| --- | --- | --- | --- |
| M0 Setup | `feature/m0-setup` | In progress | Bootstrap files committed to `main`. Harness, frontend scaffold, and infrastructure still to do. |
| M1 Master data | `feature/m1-master-data` | Not started | |
| M2 Stock in | `feature/m2-buy-entry` | Not started | |
| M3 Stock out | `feature/m3-sell-entry` | Not started | |
| M4 Stock control | `feature/m4-stock-wastage` | Not started | |
| M5 Alerts and complaints | `feature/m5-expiry-complaints` | Not started | |
| M6 Audit | `feature/m6-audit` | Not started | |
| M7 Owner reports | `feature/m7-reports` | Not started | |
| M8 Polish | `feature/m8-polish` | Not started | |

## M0 task status

- [x] Repository initialized and `origin` set
- [x] `.gitignore` (includes `env/`, `node_modules/`, `.kiro/`)
- [x] `AGENTS.md` and `progress.md`
- [x] Python requirements files
- [x] Local Python HTTP harness (stdlib only): `backend/app.py`, `scripts/local_server.py`, `scripts/check_local_api.py`
- [ ] Vite + React + Tailwind frontend scaffold
- [ ] CDK infrastructure (us-east-1): DynamoDB, Cognito, HTTP API, Lambda, S3, CloudFront, Budgets
- [ ] Username and password login (AUTH-1)
- [ ] Owner and staff roles (AUTH-3)
- [ ] Owner creates and manages accounts (AUTH-2)
- [ ] Deploy to AWS and smoke test
