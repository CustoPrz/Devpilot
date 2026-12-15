# ADR-0013: A free public demo that runs the real code on sample data

- Status: Accepted (2026-12-16)
- Builds on: ADR-0002 (modular monolith), ADR-0003 (job queue), ADR-0005 (no paid services), ADR-0009 (local models), ADR-0011 (Gate)

## Context
DevPilot should be visible from a portfolio: someone with a link and two minutes should see a review run, the approval step and an evaluation. Constraints:
- **No cost.** No paid hosting and no hosted model calls (ADR-0005).
- **No credentials.** A visitor cannot be asked to install a GitHub App, and the demo must not be able to write anywhere.
- **No fake product.** A clickable mock-up would contradict the rule that nothing only looks like it works.
- **The real model needs a GPU.** `qwen3:8b` runs on the author's machine; free hosting has no GPU.

## Decision
The demo is the same application with `DEVPILOT_DEMO=true`:
- **Sources and reviewers:** sample pull requests only (`fixtures/prs`). GitHub sign-in and the Ollama provider are switched off; the scripted reviewer runs live.
- **Real model output is recorded, not faked.** `devpilot-demo-export` copies the author's real `qwen3:8b` runs on sample pull requests (steps, tokens, findings, evaluations) into `demo/recorded.json`. On start-up `devpilot-demo-seed` loads them idempotently and marks each one `recorded`, and the UI labels them so.
- **One process.** The API serves the built web app (same origin, so cookies and CSRF need nothing special) and runs the job worker in-process. The worker code is the same; only the process boundary changes.
- **Gate without consequences.** Proposals and approvals work, but sample targets cannot be posted (ADR-0011 already refuses them).
- **Abuse limits.** Writes are limited per client IP (last `X-Forwarded-For` hop, the one the platform proxy adds) and in total per hour. New work is refused while too many jobs are open. Visitor runs and evaluations are deleted after 24 hours; recorded ones are kept.
- **Hosting.** A Docker web service on Render's free plan, with a free Neon Postgres project. The connection string is set in the Render dashboard and is never committed.

## Alternatives
- **Static case study (screenshots and video).** Never breaks, but nothing can be tried, and it proves less.
- **A small paid VPS (about 4 to 5 euros a month).** Always on, no cold start, but a fixed cost before a budget exists.
- **A hosted model in the demo.** Shows a live model but costs money per visitor and needs a key; rejected by ADR-0005.
- **Separate web host and API host.** Two deployments, cross-origin cookies and CORS for no gain at this size.

## Consequences
- The free service sleeps after about 15 minutes idle; the first visit then takes about a minute. The demo notice and the portfolio text say so.
- The demo shows exactly what the code does, including the honest result that `qwen3:8b` found 0 of 5 seeded defects.
- In-process workers are fine for one small instance. A larger deployment would run `devpilot-worker` separately, as development does.
- The Docker image is built and smoke-tested in CI (`demo-image` job), because the author's machine has no Docker.
