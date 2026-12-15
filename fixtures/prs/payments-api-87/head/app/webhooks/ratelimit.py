"""Rate limiting for inbound webhooks."""

from fastapi import Request
from redis.asyncio import Redis

WINDOW_SECONDS = 60
LIMIT_PER_WINDOW = 120


def client_key(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


async def hit(redis: Redis, key: str, limit: int, window_s: int) -> bool:
    count = await redis.incr(f"rl:{key}")
    if count == 1:
        await redis.expire(f"rl:{key}", window_s)
    return count <= limit
