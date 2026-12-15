# ADR-0011: Gate, approvals bound to content, and publishing a review

- Status: Accepted (2026-12-16)
- Builds on: ADR-0006 (models never hold write capability), ADR-0010 (GitHub App)

## Context
Slice 3 turns kept findings into the first external write: a review on the pull request. ADR-0006 fixed the principles (typed proposals, approval bound to a hash, expiry, single use, idempotent executor). This ADR fixes the concrete design.

The constraints:
- The model has already finished when a proposal is made. Nothing it produced can trigger a write by itself.
- What GitHub receives must be byte-for-byte what the human approved.
- The queue is at-least-once (ADR-0003), and GitHub has no idempotency keys for creating reviews.
- The App so far has read-only permissions.

## Decision

### One action kind: `pr_review`
One GitHub review with `event: COMMENT`: a short body plus one inline comment per selected finding, anchored to the run's head commit. DevPilot never approves a pull request or requests changes. Those carry merge consequences and stay a human act on GitHub.

### Content is built by code, not by the model
The human picks findings. Code renders the payload deterministically from them: title, severity, confidence and body of each finding, plus a footer naming the agent version and model. The model's free-text summary is not posted.

The payload is stored as JSON together with its `sha256`, over a canonical encoding (sorted keys, no whitespace). The UI shows the exact rendered text.

### Approval is bound to what the human saw
`POST /api/actions/{id}/approve` must carry the `payload_sha256` the client displayed. If it does not match the stored hash, the API answers 409 and approves nothing. Approving creates one `approvals` row:
- unique per action;
- carries the hash, the approver and an expiry of 10 minutes;
- is consumed by the executor with `UPDATE … SET consumed_at = now() WHERE consumed_at IS NULL AND expires_at > now()`.

A second consumption updates zero rows. Single use is enforced by the database, not by convention. A proposal that nobody decides on expires after 24 hours.

### Executor
The approve transaction enqueues an `execute_action` job with the idempotency key `action:{id}`. The handler:
1. Consumes the approval, moving the action to `executing`.
2. Re-reads the pull request. If its head moved past the reviewed commit, it fails with the code `stale_head`: the human approved comments about code that has since changed.
3. Looks for an existing review on the pull request whose body contains the marker `<!-- devpilot:action:{id} -->`. If it finds one, an earlier attempt already posted it (a crash between posting and recording), and it records that review instead of posting again.
4. Posts the review with an installation token down-scoped to `{"pull_requests": "write"}`. This token is minted only by the executor and never reaches agent tools.
5. Records `executed`, with the review's id and URL.

Failures are stored as stable codes (`permission_missing`, `stale_head`, `approval_expired`, `github_error`) that the UI localises.

### Permissions
Publishing needs **Pull requests: Read and write** on the App. The read-only token used for reviews is unchanged. An installation without the new permission keeps working for reviews. Publishing then fails with `permission_missing` and the UI explains how to grant it.

### Scope
Only GitHub runs can be published. Sample pull requests have nowhere to publish to. Their proposals can still be created to see the content, but approving them is refused with 422, so nothing pretends to publish.

## Alternatives considered
- **Let the human edit the text before approving.** Useful, and compatible with this design (the hash covers the edited text). Deferred to keep the first write path small.
- **Approve with one click and no hash.** Simpler, but a proposal changed between display and click (another tab, a bug, a race) would be approved unseen. The hash makes "approved what I saw" checkable.
- **Exactly-once by remembering a request id.** GitHub does not support one for reviews. The body marker plus a lookup before posting gives effectively-once delivery under at-least-once execution.

## Consequences
- The write path is small: one job, one endpoint, one token scope. It is tested against the fake GitHub, including duplicate delivery, an expired approval, a hash mismatch and a moved head.
- The user has to accept a new App permission once. This is deliberate: the write capability is visible and revocable on GitHub.
- The sign-in copy that promised "read-only" must change in the same change (docs/github-app.md).
