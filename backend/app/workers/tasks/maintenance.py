from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.log import get_logger
from app.db.session import session_scope
from app.models.connections import OAuthToken, SocialAccount
from app.models.enums import AccountHealth, NotificationKind
from app.models.identity import UserSession
from app.models.operations import Notification
from app.platforms.base import PlatformError
from app.services import tokens as token_service
from app.workers.celery_app import celery_app
from app.workers.runner import run_async

logger = get_logger("maintenance")


async def _refresh_expiring_tokens() -> dict[str, int]:
    margin = datetime.now(UTC) + timedelta(minutes=settings.token_refresh_margin_minutes)
    refreshed = 0
    failed = 0

    async with session_scope() as session:
        rows = (
            await session.scalars(
                select(SocialAccount)
                .join(OAuthToken, OAuthToken.social_account_id == SocialAccount.id)
                .where(
                    SocialAccount.is_enabled.is_(True),
                    SocialAccount.health != AccountHealth.REVOKED,
                    OAuthToken.expires_at.is_not(None),
                    OAuthToken.expires_at <= margin,
                )
                .options(selectinload(SocialAccount.token))
            )
        ).all()

        for account in rows:
            record = await token_service.load_record(session, account)
            if record is None:
                continue
            try:
                await token_service.refresh_account(session, account, record)
                refreshed += 1
            except PlatformError as exc:
                failed += 1
                if account.health is AccountHealth.NEEDS_RECONNECT:
                    session.add(
                        Notification(
                            workspace_id=account.workspace_id,
                            kind=NotificationKind.ACCOUNT_DEGRADED,
                            title=f"{account.handle} needs to be reconnected",
                            body=f"Token refresh failed: {exc.message}",
                            link=f"/accounts/{account.id}",
                            severity="critical",
                            dedupe_key=f"account_degraded:{account.id}",
                        )
                    )

    logger.info("token_refresh_sweep", refreshed=refreshed, failed=failed)
    return {"refreshed": refreshed, "failed": failed}


async def _prune_expired_sessions() -> int:
    cutoff = datetime.now(UTC) - timedelta(days=30)
    async with session_scope() as session:
        result = await session.execute(
            delete(UserSession).where(UserSession.expires_at < cutoff)
        )
        return result.rowcount or 0


@celery_app.task(name="maintenance.refresh_tokens")
def refresh_tokens() -> dict[str, int]:
    return run_async(_refresh_expiring_tokens())


@celery_app.task(name="maintenance.prune_sessions")
def prune_sessions() -> int:
    return run_async(_prune_expired_sessions())
