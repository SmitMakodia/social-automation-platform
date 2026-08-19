from __future__ import annotations

import uuid

from sqlalchemy import select

from app.core.log import get_logger
from app.db.session import session_scope
from app.models.enums import SheetSyncMode
from app.models.operations import SheetBinding
from app.services import google as google_service
from app.workers.celery_app import celery_app
from app.workers.runner import run_async

logger = get_logger("worker.sheets")


async def _sync_one(binding_id: str) -> dict:
    async with session_scope() as session:
        return await google_service.sync_binding(session, uuid.UUID(binding_id))


async def _sync_all() -> dict:
    created = 0
    async with session_scope() as session:
        bindings = (
            await session.scalars(
                select(SheetBinding).where(
                    SheetBinding.is_enabled.is_(True),
                    SheetBinding.mode == SheetSyncMode.CONTINUOUS,
                )
            )
        ).all()
        for binding in bindings:
            try:
                result = await google_service.sync_binding(session, binding.id)
                created += result.get("created", 0)
            except Exception as exc:
                binding.last_error = str(exc)[:400]
                logger.warning("sheet_sync_failed", binding=binding.name, error=str(exc))
    return {"created": created}


@celery_app.task(name="sheets.sync_binding")
def sync_binding(binding_id: str) -> dict:
    return run_async(_sync_one(binding_id))


@celery_app.task(name="sheets.sync_all")
def sync_all() -> dict:
    return run_async(_sync_all())
