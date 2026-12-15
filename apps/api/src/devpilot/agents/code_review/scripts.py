"""Scripts for the FakeProvider. Fictional output for fixture pull requests, labelled as such.

Line numbers refer to the head versions in fixtures/prs/<id>/head. One finding deliberately
points outside the diff so the validation step has something real to reject.
"""

from devpilot.llm.fake import Script

SCRIPTS: dict[str, Script] = {
    "payments-api-87": [
        [("list_changed_files", {})],
        [
            ("get_file_diff", {"path": "app/webhooks/ratelimit.py"}),
            ("get_file_diff", {"path": "app/main.py"}),
        ],
        [("search_repo", {"query": "client.host"})],
        [
            (
                "submit_review",
                {
                    "summary": "Adds a per-client limit on webhook deliveries. The client key "
                    "can be spoofed and counters can be left without expiry.",
                    "findings": [
                        {
                            "file": "app/webhooks/ratelimit.py",
                            "line": 13,
                            "severity": "high",
                            "confidence": "high",
                            "title": "Rate-limit key can be spoofed",
                            "body": "The key is the first X-Forwarded-For value, which any "
                            "client can set. Rotating the header bypasses the limit. Trust the "
                            "header only behind a known proxy, or use the last trusted hop.",
                        },
                        {
                            "file": "app/webhooks/ratelimit.py",
                            "line": 20,
                            "severity": "medium",
                            "confidence": "medium",
                            "title": "Counter may never expire",
                            "body": "INCR and EXPIRE are separate calls. If the process stops "
                            "between them the key has no TTL and the client stays limited "
                            "forever. Set both atomically, for example with a MULTI pipeline.",
                        },
                        {
                            "file": "app/main.py",
                            "line": 13,
                            "severity": "low",
                            "confidence": "medium",
                            "title": "429 response has no Retry-After header",
                            "body": "Clients cannot tell when to retry, and GitHub will "
                            "redeliver on its own schedule. Add Retry-After with the remaining "
                            "window.",
                        },
                        {
                            "file": "app/main.py",
                            "line": 214,
                            "severity": "low",
                            "confidence": "low",
                            "title": "Middleware order",
                            "body": "Rate limiting should run before body parsing middleware.",
                        },
                    ],
                },
            )
        ],
    ],
}

# Any other pull request: look at the files, then report nothing.
DEFAULT_SCRIPT: Script = [
    [("list_changed_files", {})],
    [
        (
            "submit_review",
            {
                "summary": "The scripted reviewer has no findings for this pull request.",
                "findings": [],
            },
        )
    ],
]
