# Local development

Three processes and a database. Nothing here calls a paid service or a live model: the
code review agent runs on the scripted `FakeProvider` (ADR-0005) against the sample pull
requests in `fixtures/prs/`.

## Prerequisites

- Python 3.13 and [uv](https://docs.astral.sh/uv/)
- Node 24 and pnpm 12
- PostgreSQL 18: on Windows without virtualisation use the portable script below
  (ADR-0008); anywhere with Docker, `docker compose -f infra/docker-compose.yml up db`

## First run

```powershell
./scripts/pg.ps1 up                      # portable Postgres on localhost:54329

cd apps/api
copy .env.example .env                   # local-only credentials, never committed
uv sync
uv run alembic upgrade head

cd ../web
pnpm install
```

## Every day

Run each in its own terminal:

| Process | Command (from) | URL |
|---|---|---|
| API | `uv run uvicorn devpilot.main:create_app --factory --reload --reload-dir src --port 8000` (`apps/api`) | http://127.0.0.1:8000/docs |
| Worker | `uv run devpilot-worker` (`apps/api`) | none: polls the job queue |
| Web | `pnpm dev` (`apps/web`) | http://127.0.0.1:5173 |

The worker does not reload on code changes: restart it after editing backend code.
Vite proxies `/api` to port 8000, so the browser talks to one origin.

## Trying the flow

1. Open http://127.0.0.1:5173, pick `sample-org/payments-api #87` and start a review.
2. The inspector follows the run live over Server-Sent Events: each step appears as the
   worker records it.
3. The finished run shows three findings anchored in the diff and one finding removed by
   validation (line 214 is outside every changed hunk). `deploy/.env.staging` is excluded by
   policy: its content never reaches the agent and is not stored.
4. Cancel a run while it is queued or running: it stops at the next step boundary.

Add `?lang=es` or use the switch in the sidebar for Spanish.

## Checks

```powershell
# apps/api
uv run ruff check . ; uv run ruff format --check . ; uv run mypy ; uv run pytest -q

# apps/web
pnpm gen:api     # regenerate TypeScript types from the API contract (no server needed)
pnpm build       # strict type check, then production build
```

CI runs the same commands and fails if `src/api/schema.d.ts` is out of date with the
backend contract.
