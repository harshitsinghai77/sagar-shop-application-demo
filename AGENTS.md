# AGENTS.md

Cloud shop app for one Gujarati sweets and namkeen outlet. The app is live and the shop uses it every day.
Current state, open questions and next steps: `progress.md`. The code is the source of truth for behaviour.

## Ground rules

- Production is the only AWS environment. Development runs on your machine against local DynamoDB in Docker. Nothing you do while developing may touch the shop's data.
- Build the core flow of a feature and nothing extra. Keep the UI polished.
- The lead agent decides, writes specs, runs checks and keeps `progress.md` current. Sub-agents write the code.
- Ask before deleting AWS resources or adding anything with a fixed or extra cost.
- Never commit `.env` files, credentials, keys or tokens. `.kiro/`, `.cache/` and `env/` (local venv) are git-ignored.

## Stack

- AWS `us-east-1`. One CDK stack, id `gujrati-sweets-sagar-makronia` (class `ShopStack` in `infra/app.py`, Python). Run CDK as `npx cdk ...` from `infra/`.
- One Python 3.15 Lambda on arm64, 128 MB, 10 s timeout, no VPC, handler `backend.app.lambda_handler`. Standard library plus boto3, which the Lambda runtime provides (the zip holds only `backend/*.py`). No FastAPI, no Powertools.
- `backend/app.py` holds the handler and `ROUTES`. CDK reads routes from there. `backend/routes.py` lists `PUBLIC_ROUTES` (only `GET /api/health` skips auth).
- HTTP API (`$default` stage, throttle 20 req/s, burst 40) with a Cognito JWT authorizer. Cognito groups `owner` and `staff`. Users are admin-created (`scripts/create_user.py`); self sign-up is off.
- CloudFront serves the site from S3 and `/api/*` from the HTTP API. Extensionless paths fall back to `index.html`.
- DynamoDB on demand, `deletion_protection` and RETAIN on every table. One table per entity, keyed by `id`: `gujrati-sweets-sagar-makronia-{items,vendors,purchases,batches,sales,wastage,complaints}`. Audit table `gujrati-sweets-sagar-makronia-audit`, keyed `pk`/`sk`. No GSI, no PITR (cost).
- Local tables use the same names with `gujarati-sweets-` in place of `gujrati-sweets-sagar-makronia-` (see `scripts/local_server.py`).
- Every create, edit and delete writes the entity and its audit records in one `TransactWriteItems`, through `backend/db.py` (`save_with_audit`, `update_with_audit`). Never split them.
- Deletes are soft: a `deleted` flag, or `active`, or a void. The Lambda role has no `DeleteItem` and no `BatchWriteItem`. Batches are updated for stock, never deleted. The Lambda can only put and read audit records.
- Frontend: React + Vite, JSX only, Tailwind, lint with oxlint. In-house components in `frontend/src/components/`, forms as JSON in `frontend/src/forms/`. State in `frontend/src/lib/state.js`. No Redux, no TypeScript, no `localStorage`/`sessionStorage`. Keep `brave-mcp` in `frontend/package.json`.
- AWS profile comes from the owner's `AWS_PROFILE`; never write its name. Lambda uses its IAM role.

## Running locally

Install nothing globally. Dot-source the environment in every new shell:

```powershell
. .\scripts\dev-env.ps1
.\scripts\dev.ps1                      # starts local DynamoDB (Docker), the API on :8000 and Vite on :5173
python -m scripts.create_local_tables  # first time only
python -m scripts.seed_demo; python -m scripts.seed_pilot --days 7   # first time only
```

- Docker Desktop must be running. Local DynamoDB listens on `127.0.0.1:8001`; data lives in `.cache/dynamodb`.
- `scripts/local_server.py` points boto3 at local DynamoDB with dummy keys. Every script imports it, so scripts are local by default.
- `ALLOW_PROD=1` switches a script to the real tables. Use it only for a deliberate prod task the owner asked for, and say so first.
- Verify UI changes in the dev server with the frontend-ui-agent (Brave MCP). No production builds just to check work.

## Verification commands

Run the ones that match the change. All run locally unless marked.

- Lambda package and syntax: `python -m scripts.build_lambda` (compiles every `backend/*.py`, writes `infra/build/api.zip`).
- CDK template, no AWS calls: `python -m scripts.build_lambda; cd infra; npx cdk synth`.
- Backend behaviour against local DynamoDB (Docker up): `python -m scripts.check_sales` and the matching `scripts/check_*.py` for the area you changed (`check_purchases`, `check_wastage`, `check_expiry_complaints`, `check_reports`, `check_master_data`, `check_review_fixes`). `check_local_api` needs the local API running.
- Python lint: `ruff check backend` (rules in `ruff.toml`). Only `backend/` is linted. `scripts/` and `infra/` are not.
- Python format: `ruff format --check backend`.
- Frontend lint: `cd frontend; npm run lint`.

## Deploy

`.\scripts\deploy.ps1` (Lambda zip, `cdk deploy`, site build, S3 sync, CloudFront invalidation; `-SkipSite` for Lambda/infra only).
Deploy outside shop hours (IST, see `progress.md`). New code must keep reading records the old code wrote, and the old Lambda must survive until the deploy finishes: add fields, don't rename or remove them.

## Code rules

- Python: `logging` with `logger = logging.getLogger(__name__)`, no `print` in `backend/`. Standard library first. Type-annotate public functions. Validate input at the Lambda boundary. boto3 expressions, never string-built ones. Money in integer paise (`*_paise`). Never log secrets or tokens.
- Lint and format `backend/` with ruff only. `ruff check backend` must pass before a backend change is committed. Do not add a second Python linter or formatter.
- No test suites (no pytest, no jest). Check each change with one short run of the real code against local DynamoDB.
- Code review (sub-agent) covers `backend/` and `infra/` only.
- Shell is Windows PowerShell: `Select-Object -First`, `Select-String`, `Get-Content`, not Unix tools.

## Done means

- The change does what the request asked, and nothing extra.
- The matching verification command above passes, and you ran it, not assumed it.
- `progress.md` reflects the change.
- If a check failed, `progress.md` gets a short line: which layer failed (spec, AGENTS.md, code, check, infra, deploy) and what fixed it, so the same failure does not repeat.

## Git

- `main` is protected. Work on `feature/<short-name>` or `fix/<short-name>` and commit small verified steps.
- Open a PR into `main` with what changed, how it was checked and open risks. Update `progress.md` in the PR.
- Never force push, reset hard or delete branches without asking.
