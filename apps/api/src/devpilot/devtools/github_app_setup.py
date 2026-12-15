"""Create the development GitHub App with GitHub's App manifest flow.

GitHub's manifest flow: a page posts a pre-filled App configuration to GitHub, the owner
reviews it and clicks "Create", and GitHub redirects back with a one-time code. That code
is exchanged for the App's credentials, which are written straight to `.local/` and
`apps/api/.env` (both ignored by git). Secrets are never printed.

Run from apps/api:  uv run devpilot-github-app [--org <organisation>] [--name <app name>]
"""

from __future__ import annotations

import argparse
import html
import json
import re
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

API_ROOT = Path(__file__).resolve().parents[3]
REPO_ROOT = API_ROOT.parents[1]
ENV_FILE = API_ROOT / ".env"
KEY_FILE = REPO_ROOT / ".local" / "github-app.pem"
HOST, PORT = "127.0.0.1", 5180
PUBLIC_URL = "http://127.0.0.1:5173"

# The permissions docs/github-app.md lists. Write on pull requests is used only by the executor
# that posts an approved review; every other token is down-scoped to read (ADR-0010, ADR-0011).
PERMISSIONS = {"contents": "read", "pull_requests": "write", "metadata": "read"}

ENV_KEYS = (
    "DEVPILOT_GITHUB_APP_ID",
    "DEVPILOT_GITHUB_APP_SLUG",
    "DEVPILOT_GITHUB_CLIENT_ID",
    "DEVPILOT_GITHUB_CLIENT_SECRET",
    "DEVPILOT_GITHUB_PRIVATE_KEY_PATH",
    "DEVPILOT_GITHUB_WEBHOOK_SECRET",
)


def manifest(name: str, public_url: str = PUBLIC_URL) -> dict[str, Any]:
    """The App configuration GitHub pre-fills. No webhook: GitHub cannot reach 127.0.0.1."""
    return {
        "name": name,
        "url": public_url,
        "redirect_url": f"http://{HOST}:{PORT}/callback",
        "callback_urls": [f"{public_url}/api/auth/github/callback"],
        "request_oauth_on_install": True,
        "public": False,
        "default_permissions": PERMISSIONS,
        "default_events": [],
    }


def update_env(text: str, values: dict[str, str]) -> str:
    """Replace active DEVPILOT_GITHUB_* lines with `values`; keep everything else.

    Commented examples stay as they are. Values are appended as one block at the end.
    """
    kept = [
        line
        for line in text.splitlines()
        if not any(line.strip().startswith(f"{key}=") for key in ENV_KEYS)
    ]
    while kept and not kept[-1].strip():
        kept.pop()
    block = ["", "# GitHub App created by devpilot-github-app (do not commit)"]
    block += [f"{key}={value}" for key, value in values.items()]
    return "\n".join(kept + block) + "\n"


def env_values(app: dict[str, Any], key_path: Path) -> dict[str, str]:
    values = {
        "DEVPILOT_GITHUB_APP_ID": str(app["id"]),
        "DEVPILOT_GITHUB_APP_SLUG": str(app["slug"]),
        "DEVPILOT_GITHUB_CLIENT_ID": str(app["client_id"]),
        "DEVPILOT_GITHUB_CLIENT_SECRET": str(app["client_secret"]),
        "DEVPILOT_GITHUB_PRIVATE_KEY_PATH": key_path.as_posix(),
    }
    if app.get("webhook_secret"):
        values["DEVPILOT_GITHUB_WEBHOOK_SECRET"] = str(app["webhook_secret"])
    return values


def convert(code: str, api_url: str = "https://api.github.com") -> dict[str, Any]:
    """Exchange the one-time manifest code for the App's credentials (valid for one hour)."""
    response = httpx.post(
        f"{api_url}/app-manifests/{code}/conversions",
        headers={"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"},
        timeout=20,
    )
    response.raise_for_status()
    data: dict[str, Any] = response.json()
    return data


def save(app: dict[str, Any]) -> None:
    KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    KEY_FILE.write_text(str(app["pem"]), encoding="utf-8")
    key_path = Path("../../.local/github-app.pem")  # relative to apps/api, like .env.example
    current = ENV_FILE.read_text(encoding="utf-8") if ENV_FILE.exists() else ""
    ENV_FILE.write_text(update_env(current, env_values(app, key_path)), encoding="utf-8")


def _page(body: str) -> bytes:
    return (
        "<!doctype html><meta charset='utf-8'><title>DevPilot: create the GitHub App</title>"
        "<body style='font:15px/1.5 system-ui;max-width:640px;margin:10vh auto;padding:0 16px'>"
        f"{body}</body>"
    ).encode()


def serve(name: str, org: str | None) -> None:
    state = secrets.token_urlsafe(24)
    target = (
        f"https://github.com/organizations/{org}/settings/apps/new"
        if org
        else "https://github.com/settings/apps/new"
    )
    done = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # keep codes out of the console
            return

        def _send(self, status: int, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            url = urlparse(self.path)
            if url.path == "/":
                payload = html.escape(json.dumps(manifest(name)), quote=True)
                self._send(
                    200,
                    _page(
                        f"<h1>Create the DevPilot GitHub App</h1>"
                        f"<p>GitHub will show the App <b>{html.escape(name)}</b> with read "
                        "access to code, read and write access to pull requests (to post "
                        "reviews you approve), and no webhook. Review it and "
                        "click <b>Create GitHub App</b>.</p>"
                        f"<form method='post' action='{target}?state={state}'>"
                        f"<input type='hidden' name='manifest' value='{payload}'>"
                        "<button style='font:inherit;padding:8px 14px'>Continue to GitHub</button>"
                        "</form>"
                    ),
                )
                return
            if url.path != "/callback":
                self._send(404, _page("<p>Not found.</p>"))
                return
            query = parse_qs(url.query)
            if query.get("state", [""])[0] != state or "code" not in query:
                self._send(400, _page("<p>This link does not belong to this setup run.</p>"))
                return
            try:
                app = convert(query["code"][0])
                save(app)
            except httpx.HTTPError as exc:
                self._send(
                    502, _page(f"<p>GitHub did not return the App: {html.escape(str(exc))}</p>")
                )
                return
            install = f"https://github.com/apps/{app['slug']}/installations/new"
            print(f"Created GitHub App '{app['slug']}' (id {app['id']}).")
            print(f"Private key: {KEY_FILE}")
            print(f"Settings written to {ENV_FILE}")
            self._send(
                200,
                _page(
                    "<h1>Done</h1><p>The credentials are saved on this computer, outside git. "
                    "Restart the DevPilot API and worker so they read them.</p>"
                    f"<p>Next: <a href='{install}'>install the App on a test repository</a>.</p>"
                ),
            )
            done.set()

    server = HTTPServer((HOST, PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    start = f"http://{HOST}:{PORT}/"
    print(f"Open {start} and follow the steps. Waiting for GitHub...")
    webbrowser.open(start)
    done.wait()
    server.shutdown()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--org", help="create the App in this organisation instead of your account")
    parser.add_argument("--name", help="App name; must be unique on GitHub")
    args = parser.parse_args()
    if args.org and not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})", args.org):
        parser.error("--org must be a GitHub organisation login")
    name = args.name or f"devpilot-dev-{secrets.token_hex(3)}"
    if KEY_FILE.exists():
        parser.error(
            f"{KEY_FILE} already exists: an App was set up before. Move it away to create another."
        )
    serve(name, args.org)


if __name__ == "__main__":
    main()
