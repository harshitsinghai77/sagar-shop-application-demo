# Progress

## Current state

- Live in production. Milestones M0 to M9 are merged and deployed (last deploy 2026-12-21, after PR #12). History is in git and the PRs.
- Not built: Hindi/English toggle, daily backups, seasonal and weather analytics. Loose items have no low-stock alert.
- Development runs against local DynamoDB in Docker (`docker-compose.yml`), not the live tables.
- Python lint and format for `backend/` run with ruff (`ruff.toml`, pinned in `requirements-dev.txt`). `scripts/` and `infra/` are not linted.

## Open questions for the owner

- M2 defaults: stock in packs, cost per pack, one buy per vendor bill, buy lines fixed after save, delete a buy only while no stock is used.
- Can staff mark buys paid or delete buys?
- Password policy (8 characters now).
- Kesar Peda item: keep or delete?
- Shop hours in IST, so deploys avoid them.

## Next

1. Request a Lambda concurrency increase (account limit is 10).
2. Merge `feature/login-cleanup` (sign-in only, permanent passwords).
