# AGENTS.md

Guide for AI agents and developers working in this repository.

## Project

Cloud shop management app for one Gujarati sweets and namkeen outlet.
Requirements: `Business Requirements.md`. Architecture: `Technical.md`.
Progress: `progress.md`.

## Decisions in force

- AWS region: `us-east-1` (N. Virginia). Chosen by the owner over Mumbai (`ap-south-1`) and Hyderabad (`ap-south-2`) for lower cost. Moving regions later means recreating the Cognito user pool and migrating DynamoDB data.
- AWS profile for local scripts: `personal-dev`. Create the client from a session: `boto3.Session(profile_name="personal-dev").client(...)`.
- Environment: one environment, treated as production.
- Backend: one Python 3.15 Lambda on arm64, no VPC, standard library plus the bundled boto3 only. No FastAPI or other web framework.
- Auth: Cognito user pool (Essentials, admin-created users only) with an HTTP API JWT authorizer.
- Frontend: React with Vite, JavaScript (JSX) only, no TypeScript. Tailwind CSS with a component library chosen during M0.
- Infrastructure: AWS CDK in Python (to confirm with the owner).

## Repository layout

- `backend/` Python Lambda code (planned).
- `frontend/` React + Vite app. Keep `brave-mcp` in its `package.json` because the Brave MCP tool uses it for UI testing.
- `env/` local Python virtual environment. Not committed.
- `requirements.txt` runtime dependencies. Lambda already ships boto3, so this stays empty.
- `requirements-dev.txt` local development tooling. boto3 lives here.

## Local setup (Windows PowerShell)

```powershell
.\env\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
```

Never install packages into the system Python. Activate `env` first.

## Python rules

- Use the `logging` module with a module-level logger: `logger = logging.getLogger(__name__)`. Do not use `print`.
- Standard library first. Add a dependency only when the standard library cannot do the job.
- Type-annotate public functions. Keep functions small.
- Validate input at the Lambda boundary. Never log secrets, tokens or passwords.
- Use parameterized access patterns for DynamoDB (boto3 expressions), never string-built expressions.

## Testing rules

- No pytest and no committed test suites for now.
- Verify each change with a small throwaway or permanent script under `scripts/` that exercises one behavior and asserts the result. Run it, check it passes, then move on.
- The React UI is verified through the Brave MCP tool during feature work.

## Git workflow

- `main` is the protected branch. The M0 bootstrap commit is the only direct commit on `main`.
- Work on `feature/<milestone>-<short-name>` branches, for example `feature/m0-setup`.
- Commit small, verified steps often. Each commit message names the requirement IDs it covers, when relevant.
- Open a pull request into `main` for each branch. The PR description lists requirement IDs, what changed, how it was verified and open risks.
- Run a sub-agent code review before opening each PR (python-code-review for backend, semantic_reviewer for every PR).
- Keep `progress.md` current in each PR that changes a milestone.
- Never force push, reset hard or delete branches without asking.

## Safety

- Ask before creating, changing or deleting AWS resources. Deployments cost money and some changes are hard to undo.
- Never commit `.env` files, credentials, AWS keys or tokens.
- `.kiro/` is local tooling and is ignored by git.
