// Sample data shared by all three direction prototypes.
// Fictional repository and run. Produced by the FakeProvider (see ADR-0005), not by a real model.
window.SAMPLE = {
  run: {
    id: "run_0142",
    status: "awaiting_approval",
    repo: "sample-org/payments-api",
    pr: { number: 87, title: "Add rate limiting to webhook endpoint", author: "lmartin", base: "main", head: "feat/webhook-ratelimit", files: 4, additions: 61, deletions: 7 },
    agent: { name: "Code review", version: "v3", hash: "a91f0c2" },
    provider: "fake (recorded)",
    trigger: "Manual, by you",
    startedAt: "2026-12-15 10:42:07",
    durationMs: 20100,
    tokens: { input: 18240, output: 2115 },
    estCost: null // fake provider: no cost
  },
  // t0/t1 in ms from run start. kind: system | model | tool | gate
  steps: [
    { id: 1, kind: "system", name: "Queued and claimed", t0: 0, t1: 380, detail: { worker: "worker-1", attempt: 1, lease: "60 s" } },
    { id: 2, kind: "system", name: "Snapshot PR diff", t0: 380, t1: 1600, detail: { head_sha: "3e7b9d1", files: 4, hunks: 9 } },
    { id: 3, kind: "system", name: "Apply exclusions", t0: 1600, t1: 1700, detail: { excluded: ["deploy/.env.staging"], rule: ".env*" } },
    { id: 4, kind: "model", name: "Triage changed files", t0: 1700, t1: 4900, detail: { model: "fake/recorded", input_tokens: 3912, output_tokens: 240, selected: ["app/webhooks/ratelimit.py", "app/main.py"] } },
    { id: 5, kind: "tool", name: "read_file_at_ref", t0: 5000, t1: 5100, detail: { path: "app/webhooks/ratelimit.py", ref: "3e7b9d1", bytes: 2311 } },
    { id: 6, kind: "tool", name: "read_file_at_ref", t0: 5100, t1: 5200, detail: { path: "app/main.py", ref: "3e7b9d1", bytes: 4102 } },
    { id: 7, kind: "tool", name: "search_repo", t0: 5200, t1: 5400, detail: { query: "client.host", matches: 2 } },
    { id: 8, kind: "model", name: "Review diff", t0: 5400, t1: 19800, detail: { model: "fake/recorded", input_tokens: 14328, output_tokens: 1875, stop_reason: "end_turn" } },
    { id: 9, kind: "system", name: "Validate output schema", t0: 19800, t1: 19850, detail: { schema: "ReviewResult@3", valid: true } },
    { id: 10, kind: "system", name: "Validate line references", t0: 19850, t1: 19950, detail: { kept: 3, dropped: 1, reason: "app/main.py:214 is not inside a changed hunk" } },
    { id: 11, kind: "gate", name: "Propose review comment", t0: 19950, t1: 20100, detail: { action: "post_pr_review", comments: 3, approval: "apr_0311" } }
  ],
  diff: {
    path: "app/webhooks/ratelimit.py",
    lines: [
      { n: 38, t: " ", c: "" },
      { n: 39, t: " ", c: "def client_key(request: Request) -> str:" },
      { n: 40, t: "+", c: "    forwarded = request.headers.get(\"X-Forwarded-For\")" },
      { n: 41, t: "+", c: "    if forwarded:" },
      { n: 42, t: "+", c: "        return forwarded.split(\",\")[0].strip()" },
      { n: 43, t: " ", c: "    return request.client.host" },
      { n: 44, t: " ", c: "" },
      { n: 45, t: " ", c: "" },
      { n: 46, t: "-", c: "async def hit(redis, key, limit):" },
      { n: 46, t: "+", c: "async def hit(redis, key: str, limit: int, window_s: int) -> bool:" },
      { n: 47, t: "+", c: "    count = await redis.incr(f\"rl:{key}\")" },
      { n: 48, t: "+", c: "    if count == 1:" },
      { n: 49, t: "+", c: "        await redis.expire(f\"rl:{key}\", window_s)" },
      { n: 50, t: "+", c: "    return count <= limit" }
    ]
  },
  findings: [
    { id: "F1", severity: "high", line: 42, file: "app/webhooks/ratelimit.py", title: "Rate-limit key can be spoofed", body: "The key is taken from the first X-Forwarded-For value, which any client can set. An attacker can rotate the header to bypass the limit. Trust the header only when the request comes from a known proxy, or use the last trusted hop.", confidence: "high" },
    { id: "F2", severity: "medium", line: 49, file: "app/webhooks/ratelimit.py", title: "Counter may never expire", body: "INCR and EXPIRE are two separate calls. If the process stops between them, the key has no TTL and the client stays limited permanently. Set both atomically: a pipeline with MULTI, or SET with NX and EX before INCR.", confidence: "medium" },
    { id: "F3", severity: "low", line: 50, file: "app/webhooks/ratelimit.py", title: "No test covers the 429 path", body: "tests/test_webhooks.py only exercises requests under the limit. Add a case that exceeds it and asserts the 429 response and the Retry-After header.", confidence: "medium" }
  ],
  dropped: [
    { id: "F4", file: "app/main.py", line: 214, title: "Middleware order", reason: "Line 214 is not inside a changed hunk, so the comment cannot be anchored." }
  ],
  approvals: [
    { id: "apr_0311", status: "pending", action: "Post review comment", target: "sample-org/payments-api #87", run: "run_0142", comments: 3, permission: "pull_requests: write", expires: "in 23 h 41 min", sha: "9c4e1b07d2…f018", requestedAt: "10:42" },
    { id: "apr_0309", status: "pending", action: "Post review comment", target: "sample-org/payments-api #85", run: "run_0139", comments: 1, permission: "pull_requests: write", expires: "in 2 h 05 min", sha: "51aa90c3e8…77b2", requestedAt: "08:31" },
    { id: "apr_0302", status: "executed", action: "Post review comment", target: "sample-org/ledger-ui #212", run: "run_0131", comments: 2, permission: "pull_requests: write", expires: "", sha: "0d77e4a1b9…c3e0", requestedAt: "Yesterday", decidedBy: "you" },
    { id: "apr_0298", status: "rejected", action: "Post review comment", target: "sample-org/ledger-ui #209", run: "run_0127", comments: 4, permission: "pull_requests: write", expires: "", sha: "e2c81f5590…4a1d", requestedAt: "Yesterday", decidedBy: "you" }
  ]
};
window.fmtMs = (ms) => ms < 1000 ? ms + " ms" : (ms / 1000).toFixed(1) + " s";
window.fmtN = (n) => n.toLocaleString("en-US");
