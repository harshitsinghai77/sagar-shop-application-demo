# AGENTS.md

Cloud shop app for one Gujarati sweets and namkeen outlet. The app is live and the shop uses it every day.
Current state, open questions and next steps: `progress.md`. The code is the source of truth for behaviour.

## Ground rules

- Production is the only AWS environment. Development runs on your machine against local DynamoDB in Docker. Nothing you do while developing may touch the shop's data.
- Build the core flow of a feature and nothing extra. Keep the UI polished.
- The lead agent decides, writes specs, runs checks and keeps `progress.md` current. Sub-agents write the code.
- Ask before deleting AWS resources or adding anything with a fixed or extra cost.
- Never commit `.env` files, credentials, keys or tokens. `.kiro/` and `.cache/` are git-ignored.

## Stack

- AWS `us-east-1`, one CDK stack `GujaratiSweets` (`infra/app.py`, Python). Run CDK as `npx cdk ...` from `infra/`.
- One Python 3.15 Lambda on arm64, no VPC, standard library plus bundled boto3. No FastAPI, no Powertools. `backend/app.py` holds the handler and `ROUTES`; CDK reads routes from there.
- HTTP API with a Cognito JWT authorizer, groups `owner` and `staff`, admin-created users. CloudFront serves the site and `/api/*`.
- DynamoDB on demand: one table per entity (`gujarati-sweets-<entity>`, keyed by `id`) plus `gujarati-sweets-audit` (`pk`/`sk`). No GSI, no PITR (cost).
- Every create, edit and delete writes the entity and its audit record in one `TransactWriteItems`. Never split them. The Lambda can only put and read audit records.
- Frontend: React + Vite, JSX only, Tailwind, in-house components in `frontend/src/components/`. State in `frontend/src/lib/state.js`. No Redux, no TypeScript, no `localStorage`/`sessionStorage`. Keep `brave-mcp` in `frontend/package.json`.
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

## Deploy

`.\scripts\deploy.ps1` (Lambda zip, `cdk deploy`, site build, S3 sync, CloudFront invalidation; `-SkipSite` for Lambda/infra only).
Deploy outside shop hours. New code must keep reading records the old code wrote, and the old Lambda must survive until the deploy finishes: add fields, don't rename or remove them.

## Code rules

- Python: `logging` with `logger = logging.getLogger(__name__)`, no `print` in `backend/`. Standard library first. Type-annotate public functions. Validate input at the Lambda boundary. boto3 expressions, never string-built ones. Money in integer paise (`*_paise`). Never log secrets or tokens.
- No test suites (no pytest, no jest). Check each change with one short run of the real code against local DynamoDB.
- Code review (sub-agent) covers `backend/` and `infra/` only.
- Shell is Windows PowerShell: `Select-Object -First`, `Select-String`, `Get-Content`, not Unix tools.

## Git

- `main` is protected. Work on `feature/<short-name>` or `fix/<short-name>` and commit small verified steps.
- Open a PR into `main` with what changed, how it was checked and open risks. Update `progress.md` in the PR.
- Never force push, reset hard or delete branches without asking.
