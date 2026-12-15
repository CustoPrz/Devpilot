"""GitHub webhooks: signature check, exactly-once processing per delivery, and handlers.

Only installation lifecycle events change state today: when the App is uninstalled or
suspended, its repositories stop being usable at once, without waiting for a sign-in.
Pull request events are recorded but do not start reviews yet; automatic reviews need a
per-repository opt-in, which comes with the Gate slice.
"""

import hashlib
import hmac
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from devpilot.github.models import Installation, WebhookDelivery


def signature_is_valid(secret: str, body: bytes, header: str | None) -> bool:
    if not header or not header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header)


async def record_delivery(
    s: AsyncSession, delivery_id: str, event: str, payload: dict[str, Any]
) -> bool:
    """Insert the delivery; False if it was already processed (GitHub redelivers)."""
    summary: dict[str, Any] = {}
    if repo := (payload.get("repository") or {}).get("full_name"):
        summary["repo"] = repo
    if pr := payload.get("pull_request"):
        summary["pr"] = pr.get("number")
    stmt = (
        insert(WebhookDelivery)
        .values(
            delivery_id=delivery_id[:64],
            event=event[:64],
            action=(payload.get("action") or None),
            installation_id=(payload.get("installation") or {}).get("id"),
            summary=summary,
        )
        .on_conflict_do_nothing(index_elements=[WebhookDelivery.delivery_id])
        .returning(WebhookDelivery.delivery_id)
    )
    return (await s.execute(stmt)).scalar_one_or_none() is not None


async def apply_event(s: AsyncSession, event: str, payload: dict[str, Any]) -> str:
    """Apply what we act on. Returns a short code describing what happened."""
    action = payload.get("action")
    installation_id = (payload.get("installation") or {}).get("id")
    if event != "installation" or installation_id is None:
        return "recorded"
    now = datetime.now(UTC)
    changes: dict[str, dict[str, Any]] = {
        "deleted": {"removed_at": now},
        "suspend": {"suspended_at": now},
        "unsuspend": {"suspended_at": None},
    }
    values = changes.get(str(action))
    if values is None:
        return "recorded"
    await s.execute(
        update(Installation)
        .where(Installation.id == int(installation_id))
        .values(**values, updated_at=now)
    )
    return f"installation_{action}"
