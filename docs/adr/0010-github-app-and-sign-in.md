# ADR-0010: GitHub through a read-only GitHub App, with sign-in and no stored user tokens

- Status: Accepted (2026-12-15)

## Context
Slice 2 replaces the sample pull requests with real ones. DevPilot needs three things from GitHub:
- an identity, to know who is using it;
- permission to read code and pull requests in the repositories the user chooses;
- a signal when that permission changes.

Every credential DevPilot holds is a liability. The design goal is to hold as few as possible, for as short a time as possible, and with the least power possible. Writing to GitHub (posting reviews) belongs to the Gate slice and is out of scope here.

## Decision
- **A GitHub App, not an OAuth App or a personal access token.** The user picks the repositories at installation time. Permissions are declared per App, and the App's access is revocable by uninstalling it. Required permissions: *Metadata: read*, *Contents: read*, *Pull requests: read*. Nothing else.
- **Sign-in uses the App's user authorization (OAuth web flow).** The user token is used only inside the callback:
  1. read `/user` to know who is signing in;
  2. read `/user/installations` to know which installations they can access;
  3. revoke the token right away.
  
  No user token is ever stored.
- **DevPilot keeps its own session:**
  - a random 256-bit token in an `HttpOnly`, `SameSite=Lax` cookie (`Secure` behind HTTPS);
  - only its SHA-256 is stored in `user_sessions`, so a database leak does not leak usable sessions;
  - sessions expire after 7 days by default.
- **Repository access uses installation tokens:**
  - they are minted on demand with an RS256 App JWT (valid 9 minutes);
  - they are cached in memory for 55 minutes;
  - every request explicitly **down-scopes** them to the three read permissions, so DevPilot cannot write even if someone later gives the App more permissions.
  
  The private key is read from a file path in the configuration and is never in the database or in git.
- **Workspaces:** each GitHub user gets their own workspace. Installations are linked to it at sign-in. An installation already linked to another workspace is not taken over; shared team workspaces come later. Every query is scoped by workspace, so another user's runs and installations answer 404, not 403.
- **CSRF protection:**
  - the OAuth `state` is a random value in a short-lived `HttpOnly` cookie, compared in constant time;
  - GitHub's post-installation redirect carries no `state`, so its code is never exchanged: the sign-in restarts with a fresh `state`, and GitHub approves it at once;
  - state-changing API requests are refused when the browser marks them `Sec-Fetch-Site: cross-site` or when their `Origin` differs from the app's. This adds to the `SameSite=Lax` cookie.
- **Webhooks:**
  - verified with HMAC-SHA256 (`X-Hub-Signature-256`) in constant time before anything is parsed;
  - processed once per `X-GitHub-Delivery` id;
  - only a small summary is stored, never the payload, which may contain repository content;
  - uninstall and suspend take effect at once.
  
  Pull request events are recorded but do not trigger reviews yet: automatic reviews need a per-repository opt-in, which comes with the Gate slice.
- **Snapshots:**
  - the same `PullRequestSnapshot` as the samples, built from the pull request's per-file patches and pinned to its head commit;
  - files beyond 100, binary files and patches GitHub does not return are listed as *not reviewed*, with a stable reason code;
  - head content is limited to 200 KB per file and 2 MB per pull request;
  - sensitive paths are excluded before anything is fetched.
- **Local mode:** without GitHub configuration, DevPilot runs as before, with one local workspace, no sign-in and only the sample pull requests. Anyone can clone and run it without a GitHub App.

## Alternatives considered
- **OAuth App with the `repo` scope.** The scope grants write access to every repository the user can reach, and the token acts as the user. Rejected for violating least privilege.
- **Personal access tokens pasted by the user.** We would have to store a long-lived secret, and the user would have to scope it correctly. Rejected.
- **Storing the user token to refresh installations later.** It is convenient, but it is a long-lived credential for little gain: signing in again refreshes the installations. Rejected.
- **JWT sessions with no server state.** A stolen JWT cannot be revoked before it expires, and sign-out would be cosmetic. A session table is simpler and revocable. Rejected.
- **Cloning repositories.** It needs more permissions, disk space and sandboxing. Per-file patches plus selected head files cover reviews. Revisit for whole-repository analysis.

## Consequences
- **A real GitHub App is needed for the GitHub mode.** Setup takes about ten minutes ([docs/github-app.md](../github-app.md)). Webhooks need a public URL, so they stay off in local development.
- **Repository and pull request lists are read live from GitHub.** There is no sync job and no stale cache, at the cost of one API call per list. GitHub's rate limit for an installation is far above what one user generates.
- **New installations appear after the next sign-in.** The installation flow triggers one automatically.
- **Tests run against an in-memory GitHub** behind an injected HTTP transport. It verifies the App JWT signature and the read-only token scope, and it enforces that an installation cannot see other repositories.
