from fastapi import FastAPI, Request

from app.webhooks.handlers import handle_event

app = FastAPI()


@app.post("/webhooks/github")
async def github_webhook(request: Request) -> dict[str, str]:
    payload = await request.json()
    await handle_event(payload)
    return {"status": "accepted"}
