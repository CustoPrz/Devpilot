"""GitHub API access for a GitHub App (ADR-0010).

Two kinds of credentials, both short-lived and never stored in the database:
- App JWT (RS256, 9 minutes) signed with the App's private key. It is only used to mint
  installation tokens.
- Installation tokens (1 hour), cached in memory and explicitly down-scoped to read-only
  permissions, so even an App configured with more permissions cannot write through DevPilot.

The user's OAuth token is used once at sign-in (identity and accessible installations), then
revoked.
"""

import asyncio
import contextlib
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt

API_VERSION = "2022-11-28"
READ_ONLY = {"contents": "read", "pull_requests": "read", "metadata": "read"}
# The only write scope DevPilot ever asks for, minted by the action executor alone (ADR-0011).
REVIEW_WRITE = {"pull_requests": "write"}
REPO_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")
MAX_PAGES = 10


class GitHubError(Exception):
    """GitHub could not answer as expected. Retryable unless it is a GitHubNotFoundError."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class GitHubNotFoundError(GitHubError):
    """Missing, or not visible to this installation (GitHub answers 404 for both)."""


class GitHubPermissionError(GitHubError):
    """The App lacks a permission; the user must grant it on GitHub."""


def check_repo_name(repo: str) -> str:
    if not REPO_NAME.match(repo) or ".." in repo:
        raise ValueError("Repository must look like owner/name.")
    return repo


@dataclass
class _CachedToken:
    token: str
    expires_at: float


class GitHubApp:
    def __init__(
        self,
        app_id: str,
        private_key: str,
        *,
        api_url: str = "https://api.github.com",
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._app_id = app_id
        self._key = private_key
        self._api_url = api_url.rstrip("/")
        self._transport = transport
        self._clock = clock
        self._tokens: dict[tuple[int, str], _CachedToken] = {}
        self._lock = asyncio.Lock()

    def app_jwt(self) -> str:
        now = int(self._clock())
        # iat 60 s in the past tolerates clock drift, as GitHub recommends; exp under 10 min.
        payload = {"iat": now - 60, "exp": now + 540, "iss": self._app_id}
        return jwt.encode(payload, self._key, algorithm="RS256")

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._api_url,
            timeout=20.0,
            transport=self._transport,
            headers={"X-GitHub-Api-Version": API_VERSION, "User-Agent": "devpilot"},
        )

    async def installation_token(
        self, installation_id: int, permissions: dict[str, str] | None = None
    ) -> str:
        """An installation token limited to `permissions` (read-only unless asked otherwise)."""
        scope = permissions or READ_ONLY
        key = (installation_id, ",".join(f"{k}:{v}" for k, v in sorted(scope.items())))
        async with self._lock:
            cached = self._tokens.get(key)
            if cached and cached.expires_at - self._clock() > 300:
                return cached.token
            async with self._client() as client:
                response = await client.post(
                    f"/app/installations/{installation_id}/access_tokens",
                    headers={
                        "Authorization": f"Bearer {self.app_jwt()}",
                        "Accept": "application/vnd.github+json",
                    },
                    json={"permissions": scope},
                )
            if response.status_code == 422 and scope is not READ_ONLY:
                raise GitHubPermissionError(
                    "The GitHub App does not have the permission this action needs.", 422
                )
            _raise_for(response, "Could not get an installation token")
            body = response.json()
            # GitHub returns ISO timestamps; tokens live one hour. Cache for 55 minutes.
            self._tokens[key] = _CachedToken(token=body["token"], expires_at=self._clock() + 3300)
            return str(body["token"])

    def forget(self, installation_id: int) -> None:
        for key in [k for k in self._tokens if k[0] == installation_id]:
            self._tokens.pop(key, None)

    async def post(
        self,
        installation_id: int,
        path: str,
        body: dict[str, Any],
        *,
        permissions: dict[str, str],
    ) -> httpx.Response:
        """A write. Callers name the scope explicitly; there is no default write token."""
        token = await self.installation_token(installation_id, permissions)
        async with self._client() as client:
            try:
                response = await client.post(
                    path,
                    json=body,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Accept": "application/vnd.github+json",
                    },
                )
            except httpx.TransportError as exc:
                raise GitHubError("GitHub is not reachable.") from exc
        if response.status_code == 401:
            self.forget(installation_id)
        if response.status_code == 403:
            raise GitHubPermissionError("GitHub refused the write: permission missing.", 403)
        _raise_for(response, f"GitHub request failed ({path})")
        return response

    async def get(
        self,
        installation_id: int,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        accept: str = "application/vnd.github+json",
    ) -> httpx.Response:
        token = await self.installation_token(installation_id)
        async with self._client() as client:
            try:
                response = await client.get(
                    path,
                    params=params,
                    headers={"Authorization": f"Bearer {token}", "Accept": accept},
                )
            except httpx.TransportError as exc:
                raise GitHubError("GitHub is not reachable.") from exc
        if response.status_code == 401:
            self.forget(installation_id)
        _raise_for(response, f"GitHub request failed ({path})")
        return response

    async def get_paginated(
        self, installation_id: int, path: str, *, key: str | None = None, per_page: int = 100
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for page in range(1, MAX_PAGES + 1):
            response = await self.get(
                installation_id, path, params={"per_page": per_page, "page": page}
            )
            body = response.json()
            batch: list[dict[str, Any]] = body[key] if key else body
            items.extend(batch)
            if len(batch) < per_page:
                break
        return items


class GitHubOAuth:
    """The user-to-server flow of a GitHub App, used only to identify the user."""

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        *,
        web_url: str = "https://github.com",
        api_url: str = "https://api.github.com",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._id = client_id
        self._secret = client_secret
        self._web = web_url.rstrip("/")
        self._api = api_url.rstrip("/")
        self._transport = transport

    def authorize_url(self, state: str, redirect_uri: str) -> str:
        query = urlencode({"client_id": self._id, "state": state, "redirect_uri": redirect_uri})
        return f"{self._web}/login/oauth/authorize?{query}"

    def _client(self, base: str) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=base,
            timeout=20.0,
            transport=self._transport,
            headers={"X-GitHub-Api-Version": API_VERSION, "User-Agent": "devpilot"},
        )

    async def exchange_code(self, code: str, redirect_uri: str) -> str:
        async with self._client(self._web) as client:
            response = await client.post(
                "/login/oauth/access_token",
                headers={"Accept": "application/json"},
                data={
                    "client_id": self._id,
                    "client_secret": self._secret,
                    "code": code,
                    "redirect_uri": redirect_uri,
                },
            )
        _raise_for(response, "Could not complete sign-in")
        body = response.json()
        token = body.get("access_token")
        if not token:
            # GitHub answers 200 with {"error": ...} for a bad or reused code.
            raise GitHubError("GitHub refused the sign-in code.", response.status_code)
        return str(token)

    async def _get_json(self, token: str, path: str) -> Any:
        async with self._client(self._api) as client:
            response = await client.get(
                path,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/vnd.github+json",
                },
            )
        _raise_for(response, f"GitHub request failed ({path})")
        return response.json()

    async def user(self, token: str) -> dict[str, Any]:
        body: dict[str, Any] = await self._get_json(token, "/user")
        return body

    async def installations(self, token: str) -> list[dict[str, Any]]:
        """Installations of this App that the signed-in user can access."""
        body = await self._get_json(token, "/user/installations?per_page=100")
        items: list[dict[str, Any]] = body.get("installations", [])
        return items

    async def revoke(self, token: str) -> None:
        """Best effort: the token is not needed after sign-in, so it should stop working."""
        async with self._client(self._api) as client:
            with contextlib.suppress(httpx.HTTPError):
                await client.request(
                    "DELETE",
                    f"/applications/{self._id}/token",
                    auth=(self._id, self._secret),
                    json={"access_token": token},
                    headers={"Accept": "application/vnd.github+json"},
                )


def _raise_for(response: httpx.Response, what: str) -> None:
    if response.is_success:
        return
    status = response.status_code
    if status == 404:
        raise GitHubNotFoundError(f"{what}: not found or not accessible.", status)
    if status in (403, 429) and response.headers.get("x-ratelimit-remaining") == "0":
        raise GitHubError("GitHub rate limit reached. Try again later.", status)
    raise GitHubError(f"{what}: HTTP {status}.", status)
