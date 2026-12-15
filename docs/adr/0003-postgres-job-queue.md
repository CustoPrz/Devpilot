# ADR-0003 — Postgres-backed job queue, no Redis in the MVP

- Status: Accepted (2026-12-15)

## Context
Agent runs are long (seconds to minutes). They need retries, timeouts, cancellation, idempotency and recovery after a worker crash. Volume in the MVP is low.

## Decision
We implement a small queue in our own code on PostgreSQL:
- Workers claim jobs with `SELECT … FOR UPDATE SKIP LOCKED`.
- A claimed job carries a lease (`locked_until`) that the worker renews with a heartbeat. Expired leases are reclaimed.
- Retries use exponential backoff and a maximum number of attempts.
- Each job has a unique idempotency key.
- Cancellation is cooperative: the worker checks the run's state between steps.
- Run state transitions are explicit and validated (a state machine). They are written in the same transaction as their event.

## Alternatives
- **Celery + Redis**: adds a broker, and job state lives apart from domain state, which breaks transactional consistency.
- **DBOS Transact**: durable workflows on Postgres. It is a strong option once pipelines have many checkpointed steps, and we will revisit it when a second pipeline appears.
- **Procrastinate**: a mature Postgres queue, but it hides the mechanism we want to understand and explain.

## Consequences
Enqueuing a job and changing domain state happen in one transaction, so there are no dual-write bugs. Throughput is limited by Postgres, which is far beyond MVP needs. We own roughly 300 lines of concurrency-sensitive code, which must be covered by concurrency tests.
