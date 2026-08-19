from __future__ import annotations

import uuid

from app.core.log import get_logger
from app.db.session import session_scope
from app.services import publishing as publishing_service
from app.workers.celery_app import celery_app
from app.workers.runner import run_async

logger = get_logger("worker.publishing")


async def _claim_and_dispatch() -> dict[str, int]:
    async with session_scope() as session:
        reclaimed = await publishing_service.reclaim_stalled(session)
        claimed = await publishing_service.claim_due(session)

    for target_id in claimed:
        publish_one.apply_async(args=[str(target_id)], queue="publish")

    if claimed or reclaimed:
        logger.info("scheduler_tick", claimed=len(claimed), reclaimed=reclaimed)
    return {"claimed": len(claimed), "reclaimed": reclaimed}


async def _publish(target_id: str) -> dict[str, object]:
    async with session_scope() as session:
        return await publishing_service.publish_target(session, uuid.UUID(target_id))


@celery_app.task(name="publish.claim_due")
def claim_due() -> dict[str, int]:
    return run_async(_claim_and_dispatch())


@celery_app.task(name="publish.publish_one", bind=True, max_retries=0)
def publish_one(self, target_id: str) -> dict[str, object]:
    return run_async(_publish(target_id))
