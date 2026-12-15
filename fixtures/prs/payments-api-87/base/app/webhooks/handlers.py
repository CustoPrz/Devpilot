async def handle_event(payload: dict[str, object]) -> None:
    """Dispatch a webhook payload to the matching handler."""
    action = payload.get("action")
    if action is None:
        return
