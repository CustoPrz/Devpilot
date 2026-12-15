# ADR-0008: Local development environment

- Status: Accepted (2026-12-15). Revised the same day: Docker is no longer required for local development.

## Context
The original decision made Docker Compose the only way to run PostgreSQL locally. The author's workstation cannot run Docker: hardware virtualization is disabled in firmware, and changing firmware settings is out of scope. Requiring Docker would also make "clone and run" depend on virtualization, which is not a property the project needs.

## Decision
- **PostgreSQL 18** is the only infrastructure dependency. Any reachable instance works; the app reads `DATABASE_URL`.
- **Windows without Docker**: `scripts/pg.ps1 up` downloads the official EDB binaries zip (pinned version and pinned SHA-256), initialises a cluster in `.local/pgdata` and listens on `localhost:54329`. No installer, no Windows service, no admin rights. Deleting `.local/` removes everything.
- **Machines with Docker**: `docker compose up db` from `infra/` runs the same Postgres version.
- **CI**: GitHub Actions uses a Postgres service container. This is where production parity is enforced.
- **Tests do not start databases.** The pytest suite connects to `DATABASE_URL`, creates a uniquely named throwaway database, runs Alembic migrations into it, and drops it at the end. This works the same against the portable cluster, a Compose container or CI. It replaces the earlier plan to use testcontainers, which requires Docker.
- **Python 3.13** managed by `uv`; **Node LTS + pnpm** for the web app.

## Alternatives
- Native installer (`winget install PostgreSQL`): a machine-wide service that needs admin rights. Rejected for being global state.
- Hosted Postgres (Neon, Supabase) for development: network-dependent, slow for tests, and needs an external account.
- Embedded Postgres Python packages: less transparent, with an uncertain Windows track record.

## Consequences
- The development cluster uses a fixed, documented, local-only password and listens only on localhost.
- Local and CI databases are the same major version. Minor-version drift is tolerated.
- The portable path is Windows-specific; macOS and Linux contributors use Compose or a native package.
