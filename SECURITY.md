# Security

DevPilot gives AI agents access to source code, so its security model is part of the product, not an afterthought. This page summarises that model; the decisions behind it are in [docs/adr/](docs/adr/).

## Reporting a vulnerability

Please do not open a public issue. Contact the maintainer privately through the contact details on their GitHub profile, with steps to reproduce. You will get an answer within a week.

DevPilot is an early-stage project with no production deployment yet. Do not install it on confidential code.

## Threat model in short

| Threat | Mitigation |
|---|---|
| **Prompt injection** from repository content (code, comments, PR descriptions) | Repository content reaches the model wrapped and labelled as untrusted data. The model has only read-only tools over a fixed snapshot: no shell, no network, no filesystem ([ADR-0006](docs/adr/0006-capability-separation.md)). The model never holds write capability, so an injected instruction has nothing to act with. |
| **Hallucinated or misleading findings** | Output is validated against a schema, and every `file:line` must fall inside a changed hunk, or the finding is removed and the reason is shown. |
| **Secrets in pull requests** | Sensitive paths (`.env*`, `*.pem`, `*.key`, credentials files and similar) are excluded before any content is fetched or shown to the model, and their content is never stored. |
| **Over-privileged GitHub access** | A GitHub App with *Metadata* and *Contents* read and *Pull requests* read and write. Every installation token is down-scoped on request: read-only for reviews and agent tools, and `pull_requests: write` alone for the executor that posts an approved review. Tokens are cached in memory only and expire within an hour ([ADR-0010](docs/adr/0010-github-app-and-sign-in.md), [ADR-0011](docs/adr/0011-gate-approvals-and-publishing.md)). |
| **A manipulated model posting to GitHub** | The model has finished before anything is proposed, and it cannot trigger a write. A person approves the exact content: the approval carries the hash of what was displayed and is refused if it differs. Approvals expire after 10 minutes and are consumed once by a conditional update in the database. The posted review is a comment only, never an approval or a change request. |
| **Duplicate posts** | Each approved action has one job (idempotency key) and one approval that can be consumed once. A retry after a lost response finds the review it already posted by a marker in its body instead of posting again. |
| **Posting about code that changed** | Before posting, the executor re-reads the pull request; if its head moved past the reviewed commit, it posts nothing. |
| **Stolen GitHub user tokens** | DevPilot does not keep any. The user token is used once at sign-in, to learn who the user is and which installations they can access, and is then revoked. |
| **Session theft from a database leak** | Session cookies are random 256-bit tokens. Only their SHA-256 is stored. Cookies are `HttpOnly`, `SameSite=Lax`, and `Secure` behind HTTPS. |
| **Cross-site request forgery** | The OAuth `state` is bound to a short-lived cookie and compared in constant time. State-changing requests are refused when the browser marks them as cross-site or when their `Origin` is not the app's. |
| **Forged webhooks** | Every webhook is verified with HMAC-SHA256 in constant time before parsing. Each delivery id is processed only once. Only a summary is stored, never the payload. |
| **Cross-workspace access** | Every query is scoped to the caller's workspace. Another workspace's runs and installations answer 404, and tests cover it. |
| **Runaway agents and cost** | Every run has hard limits on model calls and tokens. No paid model is called until a budget is defined ([ADR-0005](docs/adr/0005-ai-layer.md)); local models run on the user's machine. |

## Secrets in this repository

There are none. Local configuration lives in `apps/api/.env`, and private keys live in `.local/`; git ignores both. The only secret-looking value under version control is `fixtures/prs/payments-api-87/head/deploy/.env.staging`, a deliberately fake value (`fixture-not-a-real-secret`). Tests use it to prove that sensitive files are excluded. Test keys are generated at runtime.
