from __future__ import annotations

from sqlalchemy import select

from app.core.log import get_logger
from app.db.session import session_scope
from app.models.connections import SocialAccount
from app.models.enums import AccountHealth
from app.services import metrics as metrics_service
from app.workers.celery_app import celery_app
from app.workers.runner import run_async

logger = get_logger("worker.metrics")


async def _collect_all() -> dict[str, int]:
    collected = 0
    accounts = 0
    async with session_scope() as session:
        rows = (
            await session.scalars(
                select(SocialAccount).where(
                    SocialAccount.is_enabled.is_(True),
                    SocialAccount.health.notin_(
                        [AccountHealth.NEEDS_RECONNECT, AccountHealth.REVOKED]
                    ),
                )
            )
        ).all()
        for account in rows:
            result = await metrics_service.collect_for_account(session, account)
            collected += result["collected"]
            accounts += 1
    logger.info("metrics_sweep", accounts=accounts, collected=collected)
    return {"accounts": accounts, "collected": collected}


async def _refresh_rollups() -> int:
    async with session_scope() as session:
        return await metrics_service.refresh_rollups(session)


@celery_app.task(name="metrics.collect")
def collect() -> dict[str, int]:
    return run_async(_collect_all())


@celery_app.task(name="metrics.rollup")
def rollup() -> int:
    return run_async(_refresh_rollups())
