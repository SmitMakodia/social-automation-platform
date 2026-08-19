from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.api.deps import DbSession, Workspace_
from app.core import cache
from app.core.log import get_logger

router = APIRouter(prefix="/events", tags=["events"])

logger = get_logger("events")
HEARTBEAT_SECONDS = 25


async def _stream(request: Request, channel: str) -> AsyncIterator[str]:
    client = cache.client()
    pubsub = client.pubsub()
    await pubsub.subscribe(channel)

    yield f": connected to {channel}\n\n"

    try:
        while True:
            if await request.is_disconnected():
                break
            try:
                message = await asyncio.wait_for(
                    pubsub.get_message(ignore_subscribe_messages=True, timeout=5),
                    timeout=HEARTBEAT_SECONDS,
                )
            except TimeoutError:
                message = None

            if message is None:
                yield ": heartbeat\n\n"
                continue

            data = message.get("data")
            if isinstance(data, bytes):
                data = data.decode("utf-8")
            if not data:
                continue

            try:
                parsed = json.loads(data)
                event_name = parsed.get("event", "message")
            except json.JSONDecodeError:
                event_name = "message"

            yield f"event: {event_name}\ndata: {data}\n\n"
    finally:
        await pubsub.unsubscribe(channel)
        await pubsub.aclose()


@router.get("/stream")
async def stream(request: Request, context: Workspace_, session: DbSession) -> StreamingResponse:
    channel = cache.workspace_channel(str(context.workspace_id))
    await session.close()
    return StreamingResponse(
        _stream(request, channel),
        media_type="text/event-stream",
        headers={
            "cache-control": "no-cache, no-transform",
            "x-accel-buffering": "no",
            "connection": "keep-alive",
        },
    )
