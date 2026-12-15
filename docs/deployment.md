# Deploying the public demo

The public demo is DevPilot with `DEVPILOT_DEMO=true`: sample pull requests only, the scripted reviewer live, real `qwen3:8b` runs recorded from a development machine, nothing posted anywhere. The reasons are in [ADR-0013](adr/0013-public-demo.md).

It runs as one Docker web service on Render's free plan, with a free Neon Postgres database. No card is needed for either.

## 1. Database (Neon)
1. Create a project at neon.com. Pick a region close to the Render region (`render.yaml` uses Frankfurt; Neon's `aws-eu-central-1` is Frankfurt too).
2. Open **Connect**, turn **Connection pooling off** and copy the connection string. It looks like `postgresql://user:password@ep-....eu-central-1.aws.neon.tech/neondb?sslmode=require`.
   DevPilot uses asyncpg, which needs the direct endpoint, not the pooled one. The app converts the `postgresql://` prefix and `sslmode` by itself, so paste the string as Neon gives it.

## 2. Web service (Render)
1. Sign in at render.com with GitHub and allow access to the `Devpilot` repository only.
2. **New, Blueprint**, pick the repository. Render reads `render.yaml` and asks for two values:
   - `DEVPILOT_DATABASE_URL`: the Neon connection string.
   - `DEVPILOT_PUBLIC_URL`: the address visitors will use, for example `https://devpilot-demo.onrender.com` (or your own domain, step 3).
3. Apply. The first build takes a few minutes. On start the container migrates the database, loads the recorded runs and serves the app. `/health` must answer `{"status":"ok","database":"ok"}`.

Every push to `main` deploys again. The same image is built and smoke-tested by the `demo-image` CI job first.

## 3. Your own domain (optional)
Render's free web services accept custom domains with managed HTTPS.
1. In the service, **Settings, Custom Domains, Add**: for example `devpilot.example.dev`.
2. At your DNS provider add a `CNAME` record from `devpilot` to the service's `onrender.com` host. Remove any `AAAA` record for that name.
3. Wait for Render to verify the domain and issue the certificate, then set `DEVPILOT_PUBLIC_URL` to `https://devpilot.example.dev`.

## Refreshing the recorded runs
Recorded runs come from a development database with real local-model runs on sample pull requests:
```
cd apps/api
uv run devpilot-demo-export     # writes demo/recorded.json
```
Review the diff (it must contain only sample pull requests and model output), commit, push. The seed skips runs that already exist, so a redeploy only adds new ones.

## Limits and behaviour
- The free service sleeps after about 15 minutes without traffic. The next visit wakes it in about a minute.
- Writes are limited to 30 an hour per visitor and 300 an hour in total; work is refused while 20 jobs are open (`DEVPILOT_DEMO_*` settings).
- What visitors start is deleted after 24 hours. Recorded runs stay.
- GitHub sign-in and the Ollama provider are off in demo mode, whatever else is configured.
