# AGENTS.md

Guide for AI agents and developers working in this repository.

## Project

Cloud shop management app for one Gujarati sweets and namkeen outlet.
Requirements: `Business Requirements.md`. Architecture: `Technical.md`.
Progress: `progress.md`.

## Decisions in force

- Stage: POC for client feedback. Build the core flow of each feature and nothing extra. Keep the UI polished, because it has to impress the client.
- Orchestration: the lead agent decides, writes specs, runs checks and server restarts, reads logs and keeps `progress.md` current. Writing code and other bulk work go to the sub-agents.

- AWS region: `us-east-1` (N. Virginia), for lower cost. Moving regions later means recreating the Cognito user pool and migrating DynamoDB data.
- AWS profile: set on the owner's machine as the `AWS_PROFILE` environment variable. The name is never written in code or docs. The account is read at run time (`CDK_DEFAULT_ACCOUNT`, set by `scripts/dev-env.ps1`). Lambda code uses default clients and the IAM role, never a profile.
- Environment: one environment, treated as production.
- Backend: one Python 3.15 Lambda on arm64, no VPC, standard library plus the bundled boto3 only. No FastAPI, no Powertools.
- Auth: Cognito user pool (Essentials, admin-created users only) with an HTTP API JWT authorizer. Groups `owner` and `staff`.
- DynamoDB: one on-demand table per entity (`gujarati-sweets-items`, `-vendors`, keyed by `id`) plus `gujarati-sweets-audit` (`pk`/`sk`: `ITEM#<id>` for an entry's history, `DAY#<IST date>` for the daily log). The Lambda can only put and read audit records, never update or delete them. No GSI and no PITR, because both cost extra. Do not add paid DynamoDB features without asking the owner.
- Every create, edit and delete writes the entity and its audit record in one DynamoDB transaction (`TransactWriteItems`). ACID matters more than the doubled write cost. Never split these into separate writes to save money.
- Frontend: React with Vite, JavaScript (JSX) only, no TypeScript. Tailwind CSS with small in-house components in `frontend/src/components/`.
- State: use `frontend/src/lib/state.js` (`createStore`/`useStore`, built on React's `useSyncExternalStore`). Do not add Redux or another state library. Do not use `localStorage` or `sessionStorage`.
- Infrastructure: AWS CDK in Python (`infra/app.py`), CDK CLI installed locally in `infra/node_modules`.

## Nothing outside this folder

Install nothing globally or into the system Python. Before any command, dot-source the dev environment:

```powershell
. .\scripts\dev-env.ps1
```

It activates `env`, sets `AWS_REGION=us-east-1`, reads the account into `CDK_DEFAULT_ACCOUNT` (once per shell, via STS), puts the local `cdk` and `vite` on PATH, and points npm cache, pip cache and temp files at `.cache/` in the repo. `AWS_PROFILE` is not set here; it comes from the owner's machine. Use `npx` for one-off Node CLIs.

## Repository layout

- `backend/` Python Lambda code. `backend/app.py` is the handler and route table.
- `infra/` CDK stack. Routes are read from `backend.app.ROUTES`, so a route is declared once. Run CDK as `npx cdk ...` from `infra/` so the local CLI is used, not a global one.
- `frontend/` React + Vite app. Keep `brave-mcp` in its `package.json` because the Brave MCP tool uses it for UI testing.
- `scripts/` local server, dev environment and throwaway check scripts.
- `requirements.txt` runtime dependencies (empty: Lambda ships boto3). `requirements-dev.txt` local tooling.

## Running locally

```powershell
. .\scripts\dev-env.ps1
python -m scripts.seed_demo           # demo items and vendors (skips existing)
python -m scripts.local_server        # API on http://127.0.0.1:8000, uses the real DynamoDB table
cd frontend; npm run dev              # UI on http://localhost:5173, proxies /api to the local server
```

Verify UI changes with `npm run dev` and the frontend-ui-agent (Brave MCP). Do not run production builds just to check work.

## Python rules

- Use the `logging` module with a module-level logger: `logger = logging.getLogger(__name__)`. Do not use `print` in backend code.
- Standard library first. Add a dependency only when the standard library cannot do the job.
- Type-annotate public functions. Keep functions small.
- Validate input at the Lambda boundary. Never log secrets, tokens or passwords.
- Use boto3 expressions for DynamoDB, never string-built expressions.
- Money is stored as integer paise (`*_paise`), never floats.

## Testing and review rules

- Write no test cases for now, backend or frontend: no pytest, no jest, no long test scripts.
- Verify each change with one short run of the real code (a small script under `scripts/` or a quick API call). Throwaway scripts need no review.
- The shell is Windows PowerShell. Do not use Unix commands such as `head`, `tail`, `grep` or `cat`. Use `Select-Object -First`, `Select-String` and `Get-Content`.
- Code review (sub-agent) covers only the Lambda code in `backend/` and the stack in `infra/`. Do not review scripts.

## Git workflow

- `main` is the protected branch. Work on `feature/<milestone>-<short-name>` branches.
- Commit small, verified steps often. Commit messages name requirement IDs when relevant.
- Open a pull request into `main` for each branch, listing requirement IDs, what changed, how it was verified and open risks.
- Keep `progress.md` current in each PR that changes a milestone.
- Never force push, reset hard or delete branches without asking.

## Safety

- Ask before deleting AWS resources or adding anything with a fixed or extra cost.
- Never commit `.env` files, credentials, AWS keys or tokens.
- `.kiro/` and `.cache/` are ignored by git.
