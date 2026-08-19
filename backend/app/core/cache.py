from __future__ import annotations

import json
from typing import Any

import redis.asyncio as redis_asyncio

from app.core.config import settings
from app.core.log import get_logger

logger = get_logger("cache")

_client: redis_asyncio.Redis | None = None


def client() -> redis_asyncio.Redis:
    global _client
    if _client is None:
        _client = redis_asyncio.from_url(
            settings.redis_url, decode_responses=True, socket_timeout=3
        )
    return _client


async def close() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


async def get_json(key: str) -> Any | None:
    try:
        raw = await client().get(key)
    except Exception as exc:
        logger.warning("cache_read_failed", key=key, error=str(exc))
        return None
    return json.loads(raw) if raw else None


async def set_json(key: str, value: Any, ttl_seconds: int) -> None:
    try:
        await client().set(key, json.dumps(value, default=str), ex=ttl_seconds)
    except Exception as exc:
        logger.warning("cache_write_failed", key=key, error=str(exc))


async def take_json(key: str) -> Any | None:
    try:
        pipe = client().pipeline()
        pipe.get(key)
        pipe.delete(key)
        raw, _ = await pipe.execute()
    except Exception as exc:
        logger.warning("cache_take_failed", key=key, error=str(exc))
        return None
    return json.loads(raw) if raw else None


async def delete(*keys: str) -> None:
    if not keys:
        return
    try:
        await client().delete(*keys)
    except Exception as exc:
        logger.warning("cache_delete_failed", error=str(exc))


async def delete_prefix(prefix: str) -> int:
    removed = 0
    try:
        async for key in client().scan_iter(match=f"{prefix}*", count=500):
            await client().delete(key)
            removed += 1
    except Exception as exc:
        logger.warning("cache_delete_prefix_failed", prefix=prefix, error=str(exc))
    return removed


async def publish(channel: str, payload: dict[str, Any]) -> None:
    try:
        await client().publish(channel, json.dumps(payload, default=str))
    except Exception as exc:
        logger.warning("publish_failed", channel=channel, error=str(exc))


async def incr_with_expiry(key: str, ttl_seconds: int) -> int:
    try:
        pipe = client().pipeline()
        pipe.incr(key)
        pipe.expire(key, ttl_seconds, nx=True)
        count, _ = await pipe.execute()
        return int(count)
    except Exception as exc:
        logger.warning("cache_incr_failed", key=key, error=str(exc))
        return 0


def workspace_channel(workspace_id: str) -> str:
    return f"events:workspace:{workspace_id}"
