from __future__ import annotations

from sqlalchemy import select

from app.core.log import get_logger
from app.db.session import session_scope
from app.models.connections import SocialAccount
from app.models.enums import AccountHealth
from app.services import inbox as inbox_service
from app.workers.celery_app import celery_app
from app.workers.runner import run_async

logger = get_logger("worker.inbox")


async def _sync_all() -> dict[str, int]:
    threads = 0
    messages = 0
    async with session_scope() as session:
        accounts = (
            await session.scalars(
                select(SocialAccount).where(
                    SocialAccount.is_enabled.is_(True),
                    SocialAccount.health.notin_(
                        [AccountHealth.NEEDS_RECONNECT, AccountHealth.REVOKED]
                    ),
                )
            )
        ).all()
        for account in accounts:
            result = await inbox_service.sync_account(session, account)
            threads += result["threads"]
            messages += result["messages"]

    if threads or messages:
        logger.info("inbox_sweep", threads=threads, messages=messages)
    return {"threads": threads, "messages": messages}


@celery_app.task(name="inbox.sync")
def sync() -> dict[str, int]:
    return run_async(_sync_all())
