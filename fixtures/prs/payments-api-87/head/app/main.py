from fastapi import FastAPI, HTTPException, Request

from app.redis import redis
from app.webhooks.handlers import handle_event
from app.webhooks.ratelimit import LIMIT_PER_WINDOW, WINDOW_SECONDS, client_key, hit

app = FastAPI()


@app.post("/webhooks/github")
async def github_webhook(request: Request) -> dict[str, str]:
    if not await hit(redis, client_key(request), LIMIT_PER_WINDOW, WINDOW_SECONDS):
        raise HTTPException(status_code=429, detail="Too many requests")
    payload = await request.json()
    await handle_event(payload)
    return {"status": "accepted"}
