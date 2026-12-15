# ADR-0006 — Models never hold write capability; actions are approval-bound

- Status: Accepted (2026-12-15)

## Context
Agents read untrusted content: code, comments, issues and docs, any of which may contain prompt injection. Outputs that cause external writes (PR comments, issue creation) must be safe even if the model is manipulated.

## Decision
- The model only has **read-only tools** over a snapshot of the repository. It has no network access, no shell, and paths are restricted by an allowlist and an exclusion list.
- The model's output may include **proposed actions**: typed, validated and stored.
- A human approves a proposed action. The `Approval` is bound to the `sha256` of the exact payload, has an expiry, and is single-use.
- A deterministic `ActionExecutor` performs approved actions using an idempotency key. Duplicate execution is impossible by construction (a unique constraint), not by convention.
- Sensitive files are excluded before content reaches the model, logs or events. Secrets are redacted from all events.

## Consequences
Even a fully compromised model can, at worst, propose a bad action that a human sees verbatim. This boundary is the primary security argument of the product, and it is tested directly.
