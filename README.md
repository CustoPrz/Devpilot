# DevPilot

**A trust layer for AI agents that work on your code.**

*English · [Español](README.es.md)*

AI agents can now review pull requests, write code and post comments. The hard question is no longer *can an agent do this?* It is *should I let it touch my repositories, and how would I know if it got something wrong?*

DevPilot answers that with three capabilities:

| | Question it answers | How |
|---|---|---|
| **Observe** | What did the agent actually do? | Every run is an append-only record: each model call, each tool call with its input and output, tokens, timings and errors. You can follow it live or audit it later. |
| **Gate** | What will reach my repository? | The model never holds write access. It can only *propose*. An action happens only after a person approves its exact content. |
| **Prove** | Is this agent any good on *my* code? | Reproducible evaluations on your own repositories, so you choose an agent version or model on evidence, not on a demo. |

> **Status:** early and in active development. All three capabilities work end to end on a local machine. **Observe**: a code review agent runs on a scripted provider or a real local model, over sample pull requests or real ones read from GitHub. **Gate**: a person approves the exact review before it is posted. **Prove**: an evaluation suite scores a reviewer against an answer key. See [What works today](#what-works-today). DevPilot is a working name.

> **Live demo:** [devpilot.custoprz.dev](https://devpilot.custoprz.dev). Sample pull requests only: start a scripted review, approve it, run an evaluation, and open the real `qwen3:8b` runs recorded on a local GPU. Nothing is posted anywhere. It runs on a free plan, so the first visit after a quiet spell takes about a minute to wake up. How it is built: [docs/deployment.md](docs/deployment.md).

---

## Why this exists

Review bots produce comments, and LLM observability tools show generic traces. Neither tells a developer whether a particular agent can be trusted on a particular codebase, and neither separates *analysing* from *acting*.

DevPilot is built around three rules:

1. **Repository content is data, never instructions.** Code, comments and PR descriptions are untrusted. They reach the model wrapped and labelled as such. The model gets only read-only tools over a fixed snapshot: no shell, no network, no filesystem.
2. **Agent output is checked by code, not by more AI.** Structured output is validated against a schema. Every finding must point to a line that the pull request actually changed, or it is removed and the reason is recorded. Sensitive files (for example `.env*`) are excluded before the model can read them.
3. **Nothing is hidden or faked.** The UI shows what was recorded, not the model's private reasoning. Sample data and scripted output are always labelled as such.

---

## A run, end to end

![Run Inspector: a finished review with findings anchored in the diff](docs/images/run-inspector.png)

1. You pick a pull request and a reviewer: the **scripted provider** (instant, identical every time) or a **local model** running on your machine through [Ollama](https://ollama.com).
2. The API creates the run and its job in **one transaction**, so neither can exist without the other.
3. A **worker** claims the job from a queue in PostgreSQL, takes a snapshot of the PR and runs the agent loop. The loop has hard limits on model calls and tokens.
4. The agent explores the change with read-only tools (`list_changed_files`, `get_file_diff`, `read_file`, `search_repo`) and finishes by calling `submit_review` with structured findings.
5. If the submission breaks the schema, the errors go back to the model so it can correct them. Invalid output is never stored.
6. Each finding's file and line are checked against the diff. A finding on an unchanged line is **removed**, and the reason is shown.
7. The **Run Inspector** follows all of this live over Server-Sent Events. Each step appears as the worker records it, with its duration, tokens, input and output.

![Runs list with the reviewer picker](docs/images/runs.png)

### Scripted provider and a real local model

The first screenshot shows the **scripted provider**. Its findings were written in advance to exercise every part of the pipeline: three findings are kept, and one finding on line 214 is removed because that line is outside every changed hunk.

The same pull request reviewed by **`qwen3:8b` running locally** (RTX 5060, 8 GB):

![Run Inspector: the same pull request reviewed by a local 8B model](docs/images/run-inspector-local.png)

The model listed the files, read each diff and submitted one valid finding, a missing test for the 429 response. It took 25 s with the model loaded, or about 2.5 minutes from a cold start. It **missed** both bugs planted in the change: the client key can be spoofed through `X-Forwarded-For`, and `incr` with `expire` is not atomic. Reported as it happened, this shows why the **Prove** capability matters. A model's review quality has to be measured on cases with known answers, not taken from a single good-looking demo.

---

## What works today

| Area | State |
|---|---|
| Code review agent: bounded tool loop, read-only tools, structured output, schema self-correction | Working |
| Deterministic validation of every `file:line` against the diff hunks; sensitive-path exclusion | Working |
| Providers: scripted `FakeProvider` and a local model through Ollama (`qwen3:8b` by default) | Working |
| Job queue in PostgreSQL: leases, heartbeats, retries with backoff, idempotent enqueue, cancellation | Working |
| Run state machine with an append-only, gap-free event log | Working |
| Run Inspector with live progress (SSE with resume), runs list, English and Spanish UI | Working |
| Sign-in with GitHub; pull requests read through a GitHub App with down-scoped tokens; signed webhooks; per-user workspaces | Working against a real GitHub App |
| **Gate:** findings become a proposed review; approval inbox; approval bound to the hash of the exact content, single use, 10-minute expiry; effectively-once posting | Built and tested against a simulated GitHub; first post to a real pull request pending |
| **Prove:** Eval Lab; a suite of sample pull requests with seeded defects and an answer key, scored by code (file and line), every case an inspectable run, results compared across reviewers and agent versions | Working: 3 cases, 5 seeded defects ([ADR-0012](docs/adr/0012-eval-lab.md)) |
| **Prove, next:** historical fixes and human labels as cases, cost per case, regression gate in CI | Designed |
| Anthropic as the hosted provider, behind per-run and daily budgets | Designed, waiting for a defined budget |

Without a GitHub App configured, DevPilot runs in **local mode**: no sign-in, and reviews use the fictional sample pull requests in [`fixtures/prs/`](fixtures/prs/), which the UI labels as samples. With one, you sign in with GitHub and review pull requests in the repositories where you installed it ([setup guide](docs/github-app.md)).

---

## Architecture

```mermaid
flowchart LR
    subgraph Browser
        UI["Web app<br/>React 19 · TypeScript · Vite"]
    end
    subgraph Server["Modular monolith (Python 3.13)"]
        API["API<br/>FastAPI · Pydantic"]
        W["Worker<br/>agent loop · validation"]
    end
    DB[("PostgreSQL 18<br/>runs · events · findings · job queue")]
    LLM["Model provider<br/>scripted · Ollama (local)"]
    SRC["Pull request source<br/>GitHub App · samples"]

    UI -- "REST + SSE" --> API
    API -- "run + job in one transaction" --> DB
    W -- "claim · heartbeat · complete<br/>(FOR UPDATE SKIP LOCKED)" --> DB
    W -- "read-only tools" --> SRC
    W -- "messages + tool specs" --> LLM
    API -- "event log" --> DB
```

- **One database, no broker.** The job queue, the run state and the event log live in PostgreSQL. Delivery is at least once: handlers are idempotent, and a run's results and final state are written in one transaction. ([ADR-0003](docs/adr/0003-postgres-job-queue.md))
- **Explicit state machine.** Every status change goes through one validated, optimistic transition that writes its event in the same transaction. Concurrent cancels and starts cannot corrupt a run.
- **A thin AI layer, not a framework.** It defines provider-neutral message and tool types, the providers translate to and from them, and the agent loop is about 150 lines that are easy to read and explain. ([ADR-0005](docs/adr/0005-ai-layer.md), [ADR-0009](docs/adr/0009-local-models.md))
- **Least-privilege GitHub access.** A GitHub App whose installation tokens are down-scoped on every request: read-only for reviews, and `pull_requests: write` only for the executor that posts an approved review. The user's GitHub token is revoked right after sign-in, and only hashes of DevPilot's own session tokens are stored. ([ADR-0010](docs/adr/0010-github-app-and-sign-in.md), [SECURITY.md](SECURITY.md))
- **Typed contracts end to end.** The web app's API types are generated from the backend's OpenAPI schema. CI fails if they drift.

More detail: [backend architecture](docs/architecture/backend.md) · [all decisions (ADRs)](docs/adr/)

---

## Tech stack

| Layer | Choice |
|---|---|
| Backend | Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic, `uv` |
| Data | PostgreSQL 18 (also used as the job queue) |
| AI | Own provider interface and agent loop; Ollama for local models; Anthropic planned |
| Frontend | React 19, TypeScript (strict), Vite, TanStack Router and Query, react-intl (ICU) |
| Design | Own design system, "Proof", in CSS custom properties and CSS Modules ([DESIGN.md](DESIGN.md)) |
| Quality | Ruff, mypy (strict), pytest against a real Postgres, generated API types, GitHub Actions |

---

## Design

The interface uses its own design system, **Proof**. It is modelled on a proofreader's marked-up page, not on a dashboard. Two pencils carry meaning:

- **Machine blue** marks only what the agent produced.
- **Human red** marks only human decisions and external consequences.

Errors use ink and a glyph, never red, so red always means *you decide*. Code is set without ligatures, so that `<=` never turns into `≤` in a tool that reviews code. The interface meets WCAG 2.2 AA: contrast is measured, every screen works from the keyboard, and it respects reduced motion. Full rules: [DESIGN.md](DESIGN.md).

---

## Run it locally

You need Python 3.13 with [uv](https://docs.astral.sh/uv/), Node 24 with pnpm, and PostgreSQL 18. On Windows without virtualisation, a script runs a portable Postgres inside the project. Elsewhere, use Docker Compose.

```powershell
./scripts/pg.ps1 up                 # or: docker compose -f infra/docker-compose.yml up db

cd apps/api
copy .env.example .env
uv sync
uv run alembic upgrade head
uv run uvicorn devpilot.main:create_app --factory --port 8000   # terminal 1
uv run devpilot-worker                                          # terminal 2

cd ../web
pnpm install
pnpm dev                                                        # terminal 3 → http://127.0.0.1:5173
```

**Optional: a real local model, free.** Install [Ollama](https://ollama.com), run `ollama pull qwen3:8b` (about 5 GB; set `OLLAMA_MODELS` first if you want the models on another disk), and keep `DEVPILOT_OLLAMA_MODEL=qwen3:8b` in `apps/api/.env`. *Local model* then appears as a reviewer, and the picker tells you if Ollama is not running or the model is missing. The code never leaves your machine.

**Optional: real pull requests.** Run `uv run devpilot-github-app` from `apps/api` to create a GitHub App in one click, or create it by hand: [docs/github-app.md](docs/github-app.md). Reviews need read access only; posting an approved review needs *Pull requests: Read and write*. Your GitHub token is used once at sign-in and revoked; it is never stored.

Full guide: [docs/development.md](docs/development.md).

---

## Repository map

```
apps/api/        FastAPI app, worker, agent, providers, migrations, tests
apps/web/        React app (Run Inspector, runs list)
design/          design tokens (the source of truth for every colour, size and motion value)
docs/adr/        architecture decision records
docs/            architecture, development guide, discovery
fixtures/prs/    sample pull requests used in development, tests and demo mode
demo/            real local-model runs recorded for the public demo
Dockerfile       public demo image (render.yaml deploys it)
scripts/         portable PostgreSQL for Windows
```

---

## Roadmap

1. **Slice 1: local run** (done): agent, queue, validation and live inspector, on sample PRs.
2. **Slice 2: GitHub** (done): GitHub App with down-scoped tokens; sign-in without stored GitHub tokens; per-user workspaces; signed webhooks.
3. **Slice 3: Gate** (built): findings become a proposed review, approved against the hash of its exact content and posted once ([ADR-0011](docs/adr/0011-gate-approvals-and-publishing.md)).
4. **Slice 4: Prove** (built): the Eval Lab scores a reviewer against an answer key, in code, and keeps every case inspectable ([ADR-0012](docs/adr/0012-eval-lab.md)). First measurement: `qwen3:8b` found **0 of 5** seeded defects; the scripted reviewer finds 2 of 5 by construction.

Later: DevPilot as a read-only MCP server, so an agent in your editor can ask "what did the review of this PR find?".

---

*Built by Custodio Pérez as a portfolio project in applied AI engineering. The decisions behind it are recorded in [docs/adr/](docs/adr/).*
