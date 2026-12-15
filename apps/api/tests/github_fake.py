"""An in-memory GitHub for tests: the REST endpoints DevPilot uses, behind an httpx transport.

It enforces what matters for security rather than returning canned answers: the App JWT must
verify against the App's public key, installation tokens must be requested read-only, and an
installation token only sees its own repositories.
"""

import json
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

API = "https://api.github.test"
WEB = "https://github.test"
APP_ID = "424242"
CLIENT_ID = "Iv1.testclient"
CLIENT_SECRET = "test-client-secret"  # noqa: S105  (fake credential for the fake GitHub)


def make_private_key() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()


@dataclass
class FakePR:
    number: int
    title: str
    files: list[dict[str, Any]]
    head_contents: dict[str, bytes]
    author: str = "octo"
    body: str = "Please review."
    head_sha: str = "headsha1"


@dataclass
class FakeGitHub:
    private_key_pem: str
    # installation id -> {"account": login, "repos": {full_name: {number: FakePR}}}
    installations: dict[int, dict[str, Any]] = field(default_factory=dict)
    # OAuth: code -> (user, installation ids the user can access)
    codes: dict[str, tuple[dict[str, Any], list[int]]] = field(default_factory=dict)
    issued: dict[str, int] = field(default_factory=dict)  # installation token -> installation
    user_tokens: dict[str, tuple[dict[str, Any], list[int]]] = field(default_factory=dict)
    revoked: list[str] = field(default_factory=list)
    token_requests: list[dict[str, Any]] = field(default_factory=list)
    calls: list[str] = field(default_factory=list)
    # What the App was granted on GitHub. Tokens can only be narrowed to a subset of this.
    app_permissions: dict[str, str] = field(
        default_factory=lambda: {"contents": "read", "pull_requests": "read", "metadata": "read"}
    )
    token_scopes: dict[str, dict[str, str]] = field(default_factory=dict)
    reviews: dict[tuple[str, int], list[dict[str, Any]]] = field(default_factory=dict)
    # Store the next N reviews but answer 502, as if the response were lost on the way back.
    lose_review_responses: int = 0

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    # ------------------------------------------------------------------ helpers
    def _public_key(self) -> Any:
        private = serialization.load_pem_private_key(self.private_key_pem.encode(), None)
        return private.public_key()

    @staticmethod
    def _json(status: int, body: Any) -> httpx.Response:
        return httpx.Response(status, json=body)

    def _bearer(self, request: httpx.Request) -> str:
        header: str = request.headers.get("authorization", "")
        return header.removeprefix("Bearer ").strip()

    # ------------------------------------------------------------------ routing
    def handle(self, request: httpx.Request) -> httpx.Response:
        url = urlsplit(str(request.url))
        path = unquote(url.path)
        self.calls.append(f"{request.method} {path}")
        if url.netloc == urlsplit(WEB).netloc:
            return self._web(request, path)

        if request.method == "POST" and path.startswith("/app/installations/"):
            return self._installation_token(request, int(path.split("/")[3]))
        if request.method == "DELETE" and path == f"/applications/{CLIENT_ID}/token":
            self.revoked.append(json.loads(request.content)["access_token"])
            return httpx.Response(204)
        if path == "/user":
            user, _ = self.user_tokens[self._bearer(request)]
            return self._json(200, user)
        if path == "/user/installations":
            _, ids = self.user_tokens[self._bearer(request)]
            return self._json(
                200,
                {
                    "installations": [
                        {
                            "id": i,
                            "account": {"login": self.installations[i]["account"], "type": "User"},
                        }
                        for i in ids
                    ]
                },
            )

        installation = self.issued.get(self._bearer(request))
        if installation is None:
            return self._json(401, {"message": "Bad credentials"})
        repos: dict[str, dict[int, FakePR]] = self.installations[installation]["repos"]
        if path == "/installation/repositories":
            page = int(parse_qs(url.query).get("page", ["1"])[0])
            items = [{"full_name": r, "private": True} for r in repos] if page == 1 else []
            return self._json(200, {"repositories": items})

        parts = path.strip("/").split("/")  # repos/{owner}/{name}/...
        if parts[0] != "repos" or len(parts) < 4:
            return self._json(404, {"message": "Not Found"})
        repo = f"{parts[1]}/{parts[2]}"
        if repo not in repos:
            return self._json(404, {"message": "Not Found"})  # GitHub hides other repos
        pulls = repos[repo]
        if parts[3] == "pulls" and len(parts) == 4:
            return self._json(200, [self._pr_json(repo, pr) for pr in pulls.values()])
        if parts[3] == "pulls" and len(parts) >= 5:
            pr = pulls.get(int(parts[4]))
            if pr is None:
                return self._json(404, {"message": "Not Found"})
            if len(parts) == 5:
                return self._json(200, self._pr_json(repo, pr))
            if parts[5] == "reviews":
                return self._reviews(request, url.query, repo, pr)
            if parts[5] == "files":
                page = int(parse_qs(url.query).get("page", ["1"])[0])
                return self._json(200, pr.files if page == 1 else [])
        if parts[3] == "contents":
            file_path = "/".join(parts[4:])
            ref = parse_qs(url.query).get("ref", [""])[0]
            for pr in pulls.values():
                if ref == pr.head_sha and file_path in pr.head_contents:
                    return httpx.Response(200, content=pr.head_contents[file_path])
        return self._json(404, {"message": "Not Found"})

    def _reviews(
        self, request: httpx.Request, query: str, repo: str, pr: "FakePR"
    ) -> httpx.Response:
        stored = self.reviews.setdefault((repo, pr.number), [])
        if request.method == "GET":
            page = int(parse_qs(query).get("page", ["1"])[0])
            return self._json(200, stored if page == 1 else [])
        scope = self.token_scopes.get(self._bearer(request), {})
        if scope.get("pull_requests") != "write":
            return self._json(403, {"message": "Resource not accessible by integration"})
        body = json.loads(request.content)
        assert body["event"] == "COMMENT"
        review = {
            "id": 1000 + len(stored),
            "body": body["body"],
            "commit_id": body["commit_id"],
            "comments": body["comments"],
            "html_url": f"{WEB}/{repo}/pull/{pr.number}#pullrequestreview-{1000 + len(stored)}",
        }
        stored.append(review)
        if self.lose_review_responses:
            self.lose_review_responses -= 1
            return self._json(502, {"message": "Bad gateway"})
        return self._json(200, review)

    def _web(self, request: httpx.Request, path: str) -> httpx.Response:
        if path == "/login/oauth/access_token":
            form = parse_qs(request.content.decode())
            assert form["client_id"] == [CLIENT_ID]
            assert form["client_secret"] == [CLIENT_SECRET]
            code = form["code"][0]
            if code not in self.codes:
                return self._json(200, {"error": "bad_verification_code"})
            token = f"ghu_{code}"
            self.user_tokens[token] = self.codes.pop(code)  # codes are single use
            return self._json(200, {"access_token": token, "token_type": "bearer"})
        return self._json(404, {})

    def _installation_token(self, request: httpx.Request, installation_id: int) -> httpx.Response:
        claims = jwt.decode(
            self._bearer(request), self._public_key(), algorithms=["RS256"], issuer=APP_ID
        )
        assert claims["exp"] - claims["iat"] <= 600
        body = json.loads(request.content)
        self.token_requests.append(body)
        if installation_id not in self.installations:
            return self._json(404, {"message": "Not Found"})
        requested: dict[str, str] = body.get("permissions") or dict(self.app_permissions)
        levels = {"read": 1, "write": 2}
        for name, level in requested.items():
            if levels[level] > levels.get(self.app_permissions.get(name, ""), 0):
                return self._json(422, {"message": "The permissions requested are not granted"})
        token = f"ghs_{installation_id}_{len(self.issued)}"
        self.issued[token] = installation_id
        self.token_scopes[token] = requested
        return self._json(201, {"token": token, "expires_at": "2099-01-01T00:00:00Z"})

    @staticmethod
    def _pr_json(repo: str, pr: FakePR) -> dict[str, Any]:
        return {
            "number": pr.number,
            "title": pr.title,
            "body": pr.body,
            "user": {"login": pr.author},
            "html_url": f"{WEB}/{repo}/pull/{pr.number}",
            "base": {"ref": "main", "sha": "basesha1"},
            "head": {"ref": "feature", "sha": pr.head_sha},
        }


def sample_pr() -> FakePR:
    return FakePR(
        number=7,
        title="Add retry to the HTTP client",
        files=[
            {
                "filename": "src/client.py",
                "status": "modified",
                "additions": 2,
                "deletions": 1,
                "patch": (
                    "@@ -1,3 +1,4 @@\n import httpx\n-TIMEOUT = 5\n+TIMEOUT = 30\n+RETRIES = 3\n \n"
                ),
            },
            {
                "filename": "config/.env.production",
                "status": "added",
                "additions": 1,
                "deletions": 0,
                "patch": "@@ -0,0 +1 @@\n+API_KEY=not-a-real-key\n",
            },
            {
                "filename": "assets/logo.png",
                "status": "added",
                "additions": 0,
                "deletions": 0,
            },
            {
                "filename": "src/old.py",
                "status": "removed",
                "additions": 0,
                "deletions": 2,
                "patch": "@@ -1,2 +0,0 @@\n-def old():\n-    pass\n",
            },
        ],
        head_contents={
            "src/client.py": b"import httpx\nTIMEOUT = 30\nRETRIES = 3\n\n",
            "config/.env.production": b"API_KEY=not-a-real-key\n",
        },
    )
