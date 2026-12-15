# Local development

Three processes and a database. Nothing here calls a paid service. The code review agent runs
against the sample pull requests in `fixtures/prs/` with one of two reviewers, chosen per run:
the scripted `FakeProvider` (ADR-0005), or an optional local model through Ollama (ADR-0009).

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

## Optional: real pull requests (GitHub App)

Without GitHub settings DevPilot runs in local mode: no sign-in, sample pull requests only.
To review real pull requests, create a read-only GitHub App and add its credentials to
`apps/api/.env`: [github-app.md](github-app.md). Tests never call GitHub: they run against an
in-memory GitHub (`apps/api/tests/github_fake.py`) behind an injected HTTP transport.

## Optional: a local model (Ollama)

Free, and repository content never leaves the machine.

1. Install Ollama: `winget install Ollama.Ollama`, or the installer from ollama.com. To keep
   models off the system disk, set the user variable `OLLAMA_MODELS` (for example
   `D:\Ollama\models`) **before** the first pull.
2. `ollama pull qwen3:8b` (about 5 GB). It fits an 8 GB GPU with the default 16k context.
3. In `apps/api/.env`: `DEVPILOT_OLLAMA_MODEL=qwen3:8b`. Restart the API and the worker.
4. *Local model* appears in the reviewer picker. If Ollama is not running or the model is not
   installed, the option is disabled and the page says why (`GET /api/providers`).

Expect the first call after a while to take a minute or two, because Ollama loads the model
into memory. Later calls take seconds. Other settings: `DEVPILOT_OLLAMA_URL`,
`DEVPILOT_OLLAMA_CONTEXT_TOKENS`, `DEVPILOT_OLLAMA_TIMEOUT_SECONDS`.

Tests never call Ollama: the provider is tested through an injected HTTP transport.

## Trying the flow

1. Open http://127.0.0.1:5173, pick `sample-org/payments-api #87` and start a review.
2. The inspector follows the run live over Server-Sent Events: each step appears as the
   worker records it.
3. The finished run shows three findings anchored in the diff and one finding removed by
   validation (line 214 is outside every changed hunk). `deploy/.env.staging` is excluded by
   policy: its content never reaches the agent and is not stored.
4. Cancel a run while it is queued or running: it stops at the next step boundary.
5. With Ollama enabled, review the same pull request with *Local model* and compare: the
   output is real, so it differs from the scripted findings and is often weaker.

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
