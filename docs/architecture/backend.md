# Backend architecture (current state)

What exists today, and why it is shaped this way. Decisions are recorded in `docs/adr/`.

## Processes
```
apps/api  ──  one Python package `devpilot`, two entrypoints
  ├─ api     uvicorn devpilot.main:create_app --factory    HTTP (REST, later SSE)
  └─ worker  devpilot-worker                                claims and runs jobs
              both talk only to PostgreSQL
```
The API never runs agent work inline. It records intent (a run and its job, in one transaction) and returns. The worker does the slow, failure-prone work.

## Module layout
```
src/devpilot/
  config.py        settings from env (DEVPILOT_*)
  db.py            engine, sessions, Base with deterministic constraint names
  main.py          FastAPI factory; /health; cross-site write guard
  runtime.py       wiring shared by API and worker: providers, GitHub App client
  worker.py        poll loop: reap → claim → handle → complete | fail
  api/             HTTP routers (runs, sources, providers, auth, github) and schemas
  auth/
    models.py      User, UserSession (only the SHA-256 of a session token is stored)
    service.py     sessions, user upsert, linking installations to a workspace
  github/
    client.py      GitHubApp (JWT → down-scoped, cached installation token), GitHubOAuth
    source.py      GitHubSource: repos, pulls, PR snapshot with size limits
    webhooks.py    HMAC check, delivery dedupe, installation lifecycle
    models.py      Installation, WebhookDelivery
  sources/         PR snapshot model, unified-diff parser, sensitive-file exclusions
  llm/             LLMProvider interface; FakeProvider, OllamaProvider
  agents/code_review/  agent loop, read-only tools, output schema, line validation
  actions/
    render.py      deterministic review payload from findings; canonical sha256
    service.py     propose, approve (hash must match), reject; one open proposal per run
    executor.py    consume approval once → check head → find marker → post with write token
    models.py      ProposedAction, Approval (single use), ActionEvent (audit trail)
  evals/
    cases.py       suite loader: fixture PR + answer key (expected and acceptable issues)
    score.py       pure, one-to-one matching of kept findings to issues by file and line
    models.py      EvalRun (frozen copy of the cases); its review runs link back by eval_run_id
  runs/
    domain.py      pure state machine (no I/O): statuses, allowed edges, cancel rules
    models.py      Workspace, Run, RunEvent (append-only, per-run gap-free seq)
    service.py     transition(): validate → optimistic UPDATE → event, same transaction
  jobs/
    models.py      Job table with partial indexes
    queue.py       enqueue / claim / heartbeat / complete / fail / reap_expired
```
Modules are organised **by domain** (runs, jobs, auth, github, llm, agents, actions, evals). Inside a module, `domain` holds pure rules that are trivially unit-testable, `service` holds use cases, and `models` holds persistence. There are no repository interfaces over SQLAlchemy: they would add indirection without a second implementation. Ports and adapters appear only where substitution is real (LLM provider, GitHub client).

## Key mechanisms

### Run state machine
`queued → running → succeeded | failed | cancelling → cancelled`, plus `queued → cancelled` and `running → queued` for retries. "Waiting for approval" is **not** a run state: a run ends when its proposals exist, and approvals have their own lifecycle. A finished run's outcome therefore never changes.

`transition()` updates with `WHERE status = :expected`. Under concurrency, Postgres serialises the two UPDATEs on the row lock. The loser re-reads the row, matches zero rows, and gets `ConcurrentUpdateError`. This is tested: a cancel racing a worker start, where exactly one wins.

### Event log
Each run has an append-only `run_events` table. The next `seq` is reserved by incrementing `runs.last_event_seq` in the same transaction (a row lock, so there are no gaps and no duplicates, even under concurrent appends; also tested). Gap-free sequences let the UI resume a live stream with SSE `Last-Event-ID`.

### Job queue (ADR-0003)
- **Claim**: `UPDATE … WHERE id = (SELECT … FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING *`. Workers never wait on each other's locked rows.
- **Lease**: `locked_until` from database time. Long jobs `heartbeat()`. A reaper returns jobs whose lease expired to the queue, or fails them if they have no attempts left.
- **Fencing**: complete, fail and heartbeat all require `locked_by = me AND status = running`. A worker that stalled past its lease cannot overwrite the job's new owner (tested).
- **Retries**: exponential backoff `base · 2^(n−1)`, capped, with jitter so that failed jobs don't retry in lockstep (jitter is injectable for deterministic tests).
- **Idempotent enqueue**: a unique `idempotency_key` plus `ON CONFLICT DO NOTHING` returns the existing job.
- **Delivery semantics**: at-least-once. Exactly-once is not possible across a crash boundary; instead, handlers are idempotent and external side effects carry their own keys (ADR-0006).

## Testing strategy
| Layer | How | Example |
|---|---|---|
| Pure domain | Plain unit tests, no I/O | Every non-terminal state can reach a terminal state |
| Persistence and concurrency | Real Postgres; a throwaway database per test session, migrated with Alembic | Five concurrent workers claim 20 jobs with no duplicates |
| HTTP | ASGI in-process client with lifespan | `/health` returns 503 without leaking credentials |
| Migrations (CI) | upgrade → downgrade → upgrade → `alembic check` | Models and migrations never drift |

SQLite and mocks are not used for database behaviour: `SKIP LOCKED`, JSONB, enums and row-lock semantics are exactly what is under test.

## Interview questions this code should let you answer
1. Why `SKIP LOCKED` rather than `SELECT … FOR UPDATE`, and what happens to throughput with each?
2. What is a lease, and why is a lease without fencing unsafe?
3. Why at-least-once and not exactly-once? Where does idempotency live?
4. Why take the time from `now()` in Postgres instead of from the worker?
5. How does optimistic concurrency on `status` differ from `SELECT … FOR UPDATE` followed by an update?
6. Why is "waiting for approval" not a run status?
7. What does a "transactional enqueue" buy you over publishing to Redis after commit?
8. Why a GitHub App instead of an OAuth App or a personal token? What does an installation token give you that a user token does not?
9. Why is the user's OAuth token revoked right after sign-in, and what would storing it cost you?
10. How does down-scoping an installation token limit the damage of a bug in the agent's tools?
11. Why store only a hash of the session token? What does an attacker with a database dump get?
12. How does the `state` parameter stop login CSRF, and why is a SameSite cookie not enough on its own for writes?
13. A webhook arrives twice. What makes processing it twice harmless?
14. Another workspace's run id is guessed correctly. Why should the API answer 404 and not 403?
15. Why does the approve request carry the hash of the content, and what attack or bug does it stop?
16. GitHub has no idempotency key for creating reviews. How does DevPilot avoid posting twice under at-least-once delivery?
17. Why is "single use" enforced with a conditional UPDATE instead of reading the row and then writing it?
18. Why does the executor refuse to post when the pull request head moved, even though GitHub would accept it?
19. Why is the review rendered by code from findings instead of letting the model write the comment?
20. Why is an evaluation scored by matching file and line instead of asking a model whether a finding is right? What does each approach miss?
21. Why are scores computed when the result is read rather than stored? What would a stored score have to stay consistent with?
22. Why does an evaluation run each case as an ordinary review run instead of in a separate test harness?
23. A finding is not on the answer key. Why does DevPilot call it "unexpected" and not "false positive"?
