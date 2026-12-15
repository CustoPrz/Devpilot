# ADR-0002 — Modular monolith with api, worker and web processes

- Status: Accepted (2026-12-15)

## Context
One developer, an MVP, and a need for asynchronous agent runs. Microservices would add network boundaries, deployment and consistency problems without adding value.

## Decision
- One Python codebase (`apps/api`) with two entrypoints: `api` (FastAPI) and `worker`.
- `apps/web` is a separate SPA.
- PostgreSQL is the only infrastructure dependency.
- The code is organised **by domain module**: `runs`, `agents`, `reviews`, `approvals`, `evals`, `integrations/github`, `llm`.
- Each module has a light `domain` / `service` / `adapters` split. Ports and adapters are used only where substitution is real: LLM providers and the GitHub client.
- Live progress uses **Server-Sent Events**. Run events are stored append-only; the worker sends `NOTIFY`, and the API relays to clients that resume with `Last-Event-ID`.

## Alternatives
- Microservices: rejected as premature.
- WebSockets: the stream is one-directional, so SSE is simpler and reconnects natively.
- Polling: acceptable as a fallback, but it is worse UX for live runs.

## Consequences
Module boundaries are enforced by convention and import-linting rules, not by the network. Modules can be extracted later if load or team size requires it.
