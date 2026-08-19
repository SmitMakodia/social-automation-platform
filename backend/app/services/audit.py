from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.identity import AuditLog

REDACTED_KEYS = frozenset(
    {"password", "password_hash", "access_token", "refresh_token", "client_secret", "token"}
)


def _scrub(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        key: ("[redacted]" if key.lower() in REDACTED_KEYS else value)
        for key, value in payload.items()
    }


async def record(
    session: AsyncSession,
    *,
    action: str,
    entity_type: str,
    entity_id: str | uuid.UUID | None = None,
    workspace_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
    actor_label: str = "system",
    changes: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        workspace_id=workspace_id,
        actor_id=actor_id,
        actor_label=actor_label,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        changes=_scrub(changes or {}),
        ip_address=ip_address,
    )
    session.add(entry)
    return entry
