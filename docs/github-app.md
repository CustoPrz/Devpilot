# Setting up the GitHub App

DevPilot reads pull requests through a GitHub App that you create and own. It takes about ten minutes. Without it, DevPilot runs in local mode with the sample pull requests only. The design is explained in [ADR-0010](adr/0010-github-app-and-sign-in.md).

Use a personal account or a test organisation, with repositories you are allowed to share with a tool under development. Do not install it on company or confidential code.

## Quick way: one command

From `apps/api`, run `uv run devpilot-github-app` (add `--org <name>` for an organisation). It uses GitHub's [App manifest flow](https://docs.github.com/en/apps/sharing-github-apps/registering-a-github-app-from-a-manifest):

1. It opens a local page that sends GitHub the configuration in the table below, already filled in.
2. You review it on GitHub and click **Create GitHub App**.
3. GitHub returns a one-time code; the command exchanges it for the App's credentials and writes the private key to `.local/github-app.pem` and the settings to `apps/api/.env`. Nothing is printed and nothing enters git.

Then restart the API and worker and continue at step 4. The manual steps below do the same by hand.

## 1. Create the App

On GitHub, go to **Settings → Developer settings → GitHub Apps → New GitHub App**.

| Field | Value |
|---|---|
| GitHub App name | Something unique, e.g. `devpilot-<your-login>-dev` |
| Homepage URL | `http://127.0.0.1:5173` |
| Callback URL | `http://127.0.0.1:5173/api/auth/github/callback` |
| Expire user authorization tokens | Checked |
| Request user authorization (OAuth) during installation | Checked |
| Setup URL | Leave empty |
| Webhook → Active | **Unchecked** for local development (GitHub cannot reach `127.0.0.1`) |
| Repository permissions | **Contents: Read-only**, **Pull requests: Read and write**, Metadata: Read-only (added automatically) |
| Organization and account permissions | None |
| Where can this GitHub App be installed? | Only on this account |

*Pull requests: Read and write* is needed only to post a review you approved (ADR-0011). Reviews and the agent's tools always use tokens down-scoped to read-only; the write scope is minted only by the executor, for one approved action. With *Pull requests: Read-only* everything works except posting, which fails with a clear message.

The sign-in page describes this access (`signin.fact.readOnly` in `apps/web/src/i18n/en.ts` and `es.ts`). If the permissions change, update that copy in the same change.

### Adding the write permission to an existing App

1. On GitHub: **Settings → Developer settings → GitHub Apps → your App → Permissions & events**. Set **Pull requests** to **Read and write** and save.
2. GitHub asks the owner of each installation to accept the new permission: **Settings → Applications → Installed GitHub Apps → your App → Review request**, then accept.
3. Nothing changes in DevPilot; the next approved review can be posted.

Use exactly `127.0.0.1` in the URLs, not `localhost`. The session cookie belongs to the host name the browser uses, so the two must match.

## 2. Collect the credentials

On the App's page, after creating it:

1. Note the **App ID** and the **Client ID**. The **slug** is the last part of the App's public URL (`https://github.com/apps/<slug>`).
2. **Generate a new client secret** and copy it now; GitHub shows it only once.
3. **Generate a private key.** GitHub downloads a `.pem` file. Move it to `.local/github-app.pem` in the repository root. The `.local/` folder and `*.pem` files are ignored by git.

## 3. Configure DevPilot

Add the values to `apps/api/.env`, which is ignored by git:

```dotenv
DEVPILOT_GITHUB_APP_ID=123456
DEVPILOT_GITHUB_APP_SLUG=devpilot-yourlogin-dev
DEVPILOT_GITHUB_CLIENT_ID=Iv23li...
DEVPILOT_GITHUB_CLIENT_SECRET=...
DEVPILOT_GITHUB_PRIVATE_KEY_PATH=D:/path/to/DevPilot/.local/github-app.pem
```

Restart the API and the worker. `GET /api/session` should now report `"mode": "github"`.

## 4. Sign in and install

1. Open http://127.0.0.1:5173. You are sent to the sign-in page.
2. **Sign in with GitHub**, then authorise the App.
3. Choose **Add repositories** on the runs page. Install the App on one or more test repositories; GitHub brings you back signed in.
4. Pick a repository and an open pull request, and start a review.

## Webhooks (deployed instances only)

When DevPilot runs on a public HTTPS address, set the webhook in the App:

- **URL:** `https://<your-host>/api/webhooks/github`
- **Secret:** a long random value, also set as `DEVPILOT_GITHUB_WEBHOOK_SECRET`
- **Events:** *Pull request*. Installation events are always sent.

Also set `DEVPILOT_PUBLIC_URL=https://<your-host>` and `DEVPILOT_COOKIE_SECURE=true`, and update the Callback URL.

## Troubleshooting

| Symptom | Cause |
|---|---|
| The sign-in page says the sign-in could not be verified | The sign-in took more than 10 minutes, or the URLs mix `localhost` and `127.0.0.1` |
| No repositories after installing | Sign out and sign in again. Installations are linked at sign-in. |
| The review fails with *Could not get an installation token: HTTP 422* | The App lacks one of the three read permissions. Add it and accept the new permissions on the installation. |
| The review fails with *not available any more* | The pull request was closed, or the App was removed from that repository |
