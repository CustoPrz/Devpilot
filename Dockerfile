# Public demo image: one process serves the API, the web app and the
# in-process worker (ADR-0013). Local development does not use this file.

# --- web build -------------------------------------------------------------
FROM node:24-slim AS web
WORKDIR /src/apps/web
RUN npm install -g pnpm@12.29.0
COPY apps/web/package.json apps/web/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY apps/web/ ./
# The design tokens live at the repo root (the single source of truth).
COPY design/ /src/design/
# The generated API types are committed, so the build needs no Python.
RUN pnpm exec tsc -p tsconfig.json && pnpm exec vite build

# --- runtime ---------------------------------------------------------------
FROM python:3.13-slim AS runtime
COPY --from=ghcr.io/astral-sh/uv:0.13.1 /uv /usr/local/bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv

# The repo layout is kept so that fixtures/, evals/ and demo/ resolve
# the same way they do in development.
WORKDIR /app/apps/api
COPY apps/api/pyproject.toml apps/api/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY apps/api/ ./
RUN uv sync --locked --no-dev

COPY fixtures/ /app/fixtures/
COPY evals/ /app/evals/
COPY demo/ /app/demo/
COPY --from=web /src/apps/web/dist /app/web

RUN useradd --system --uid 10001 devpilot && chown -R devpilot /app
USER devpilot

ENV PATH="/app/.venv/bin:$PATH" \
    DEVPILOT_DEMO=true \
    DEVPILOT_WORKER_IN_PROCESS=true \
    DEVPILOT_COOKIE_SECURE=true \
    DEVPILOT_STATIC_DIR=/app/web \
    DEVPILOT_FIXTURES_DIR=/app/fixtures/prs \
    DEVPILOT_EVALS_DIR=/app/evals \
    DEVPILOT_DEMO_SEED_FILE=/app/demo/recorded.json

EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && devpilot-demo-seed && exec uvicorn devpilot.main:create_app --factory --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
