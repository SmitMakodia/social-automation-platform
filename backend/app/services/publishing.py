from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import cache
from app.core.config import settings
from app.core.log import get_logger
from app.models.connections import PlatformTarget, SocialAccount
from app.models.content import Post, PostTarget
from app.models.enums import (
    AccountHealth,
    ErrorClass,
    NotificationKind,
    PostStatus,
    TargetStatus,
)
from app.models.media import PostMedia
from app.models.operations import Notification
from app.models.telemetry import PublishAttempt
from app.platforms import registry
from app.platforms.base import MediaRef, PlatformError, PublishJob, next_attempt_at
from app.platforms.capabilities import blocking
from app.platforms.capabilities import validate as validate_capability
from app.services import media as media_service
from app.services import posts as post_service
from app.services import quota as quota_service
from app.services import tokens as token_service

logger = get_logger("publishing")


async def claim_due(session: AsyncSession, *, limit: int | None = None) -> list[uuid.UUID]:
    batch = limit or settings.scheduler_claim_batch_size
    claim_id = uuid.uuid4()

    result = await session.execute(
        text(
            """
            UPDATE post_targets
               SET status = 'publishing',
                   claimed_at = now(),
                   claim_id = :claim_id
             WHERE id IN (
                   SELECT id
                     FROM post_targets
                    WHERE status = 'scheduled'
                      AND scheduled_at <= now()
                      AND (next_attempt_at IS NULL OR next_attempt_at <= now())
                    ORDER BY scheduled_at
                      FOR UPDATE SKIP LOCKED
                    LIMIT :batch
             )
         RETURNING id
            """
        ),
        {"claim_id": claim_id, "batch": batch},
    )
    claimed = [row[0] for row in result.fetchall()]
    if claimed:
        session.expire_all()
    return claimed


async def reclaim_stalled(session: AsyncSession) -> int:
    cutoff = datetime.now(UTC) - timedelta(seconds=settings.scheduler_lease_timeout_seconds)
    result = await session.execute(
        update(PostTarget)
        .where(
            PostTarget.status == TargetStatus.PUBLISHING,
            PostTarget.claimed_at.is_not(None),
            PostTarget.claimed_at < cutoff,
        )
        .values(status=TargetStatus.SCHEDULED, claimed_at=None, claim_id=None)
    )
    count = result.rowcount or 0
    if count:
        session.expire_all()
        logger.warning("reclaimed_stalled_targets", count=count)
    return count


async def _load_target(session: AsyncSession, target_id: uuid.UUID) -> PostTarget | None:
    return await session.scalar(
        select(PostTarget)
        .where(PostTarget.id == target_id)
        .options(
            selectinload(PostTarget.media_links).selectinload(PostMedia.asset),
            selectinload(PostTarget.post),
        )
    )


async def _record_attempt(
    session: AsyncSession,
    target: PostTarget,
    *,
    step: str,
    succeeded: bool,
    latency_ms: int,
    error: PlatformError | None = None,
    response: dict | None = None,
    request: dict | None = None,
) -> None:
    session.add(
        PublishAttempt(
            post_target_id=target.id,
            workspace_id=target.workspace_id,
            platform=target.platform,
            attempt_no=target.attempt_count,
            step=step,
            succeeded=succeeded,
            http_status=error.http_status if error else 200,
            error_class=error.error_class if error else None,
            error_code=error.code if error else None,
            error_message=error.message if error else None,
            latency_ms=latency_ms,
            retry_after_seconds=error.retry_after_seconds if error else None,
            request_snapshot=request or {},
            response_snapshot=response or {},
        )
    )
    await session.flush()


async def _emit(target: PostTarget, event: str, payload: dict) -> None:
    await cache.publish(
        cache.workspace_channel(str(target.workspace_id)),
        {
            "event": event,
            "post_id": str(target.post_id),
            "target_id": str(target.id),
            "platform": target.platform.value,
            **payload,
        },
    )


async def _platform_target_external_id(
    session: AsyncSession, target: PostTarget
) -> str | None:
    if target.platform_target_id is None:
        return None
    row = await session.get(PlatformTarget, target.platform_target_id)
    if row is None:
        return None
    return row.external_id


async def publish_target(session: AsyncSession, target_id: uuid.UUID) -> dict[str, object]:
    target = await _load_target(session, target_id)
    if target is None:
        return {"status": "missing"}

    if target.status is not TargetStatus.PUBLISHING:
        return {"status": "not_claimed", "actual": target.status.value}

    if target.external_post_id:
        target.status = TargetStatus.PUBLISHED
        target.claimed_at = None
        return {"status": "already_published", "external_post_id": target.external_post_id}

    account = await session.get(SocialAccount, target.social_account_id)
    if account is None or not account.is_enabled:
        return await _fail(
            session,
            target,
            PlatformError(
                "The connected account is disabled",
                error_class=ErrorClass.PERMISSION_DENIED,
                code="account_disabled",
            ),
        )

    if account.health in {AccountHealth.NEEDS_RECONNECT, AccountHealth.REVOKED}:
        return await _fail(
            session,
            target,
            PlatformError(
                f"{account.handle} needs to be reconnected",
                error_class=ErrorClass.AUTH_EXPIRED,
                code="account_needs_reconnect",
            ),
        )

    assets = [link.asset for link in sorted(target.media_links, key=lambda x: x.position)]
    for asset in assets:
        await media_service.ensure_public_url(session, asset)

    platform_target_external_id = await _platform_target_external_id(session, target)

    issues = validate_capability(
        target.platform,
        body=target.body,
        media=[media_service.to_candidate(a) for a in assets],
        options=target.platform_options or {},
        title=target.post.title if target.post else None,
        publish_target_id=platform_target_external_id,
    )
    hard = blocking(issues)
    if hard:
        return await _fail(
            session,
            target,
            PlatformError(
                hard[0].message,
                error_class=ErrorClass.VALIDATION_FAILED,
                code=hard[0].code,
                response={"issues": [i.as_dict() for i in hard]},
            ),
        )

    adapter = registry.adapter_for(target.platform)

    try:
        bundle = await token_service.usable_bundle(session, account)
    except PlatformError as exc:
        return await _fail(session, target, exc)

    live_snapshot = None
    try:
        live_snapshot = await adapter.quota(bundle, account.external_id)
        await quota_service.store_snapshot(
            session, account_id=account.id, snapshot=live_snapshot
        )
    except PlatformError:
        live_snapshot = None

    decision = await quota_service.check_publish(
        session, account=account, body=target.body, live_snapshot=live_snapshot
    )
    if not decision.allowed:
        return await _defer(session, target, decision)

    job = PublishJob(
        target_id=target.id,
        workspace_id=target.workspace_id,
        platform=target.platform,
        account_external_id=account.external_id,
        body=target.body,
        media=[
            MediaRef(
                asset_id=asset.id,
                kind=asset.kind.value,
                mime_type=asset.mime_type,
                public_url=asset.public_url,
                local_path=str(media_service.storage_path(asset.storage_key)),
                byte_size=asset.byte_size,
                width=asset.width,
                height=asset.height,
                duration_ms=asset.duration_ms,
                alt_text=asset.alt_text,
            )
            for asset in assets
        ],
        options=target.platform_options or {},
        variant=target.variant,
        publish_target_id=platform_target_external_id,
        idempotency_key=target.idempotency_key,
        attempt=target.attempt_count + 1,
    )

    target.attempt_count += 1
    started = time.perf_counter()

    try:
        result = await adapter.publish(bundle, job)
    except PlatformError as exc:
        latency = int((time.perf_counter() - started) * 1000)
        await _record_attempt(
            session,
            target,
            step="publish",
            succeeded=False,
            latency_ms=latency,
            error=exc,
            request={"body_length": len(target.body), "media_count": len(assets)},
        )
        return await _fail(session, target, exc)

    latency = int((time.perf_counter() - started) * 1000)
    target.status = TargetStatus.PUBLISHED
    target.external_post_id = result.external_post_id
    target.permalink = result.permalink
    target.published_at = result.published_at
    target.claimed_at = None
    target.claim_id = None
    target.last_error_class = None
    target.last_error_message = None
    target.defer_reason = None

    await _record_attempt(
        session,
        target,
        step="publish",
        succeeded=True,
        latency_ms=latency,
        response={"external_post_id": result.external_post_id},
        request={"body_length": len(target.body), "media_count": len(assets)},
    )
    await quota_service.record_usage(
        session,
        workspace_id=target.workspace_id,
        account_id=account.id,
        platform=target.platform,
        operation="publish",
        units=result.units_consumed,
        monetary_cost_usd=result.monetary_cost_usd,
        metadata={"target_id": str(target.id)},
    )
    for asset in assets:
        asset.usage_count += 1

    await _sync_post_status(session, target)
    await _emit(
        target,
        "publish.succeeded",
        {"permalink": result.permalink, "external_post_id": result.external_post_id},
    )

    logger.info(
        "published",
        platform=target.platform.value,
        target_id=str(target.id),
        latency_ms=latency,
        cost_usd=result.monetary_cost_usd,
    )
    return {
        "status": "published",
        "external_post_id": result.external_post_id,
        "latency_ms": latency,
        "cost_usd": result.monetary_cost_usd,
    }


async def _defer(
    session: AsyncSession, target: PostTarget, decision: quota_service.QuotaDecision
) -> dict[str, object]:
    target.status = TargetStatus.SCHEDULED
    target.claimed_at = None
    target.claim_id = None
    target.defer_reason = decision.reason
    target.next_attempt_at = decision.retry_at or datetime.now(UTC) + timedelta(minutes=30)

    await _emit(
        target,
        "publish.deferred",
        {"reason": decision.reason, "retry_at": target.next_attempt_at.isoformat()},
    )
    logger.info(
        "publish_deferred",
        platform=target.platform.value,
        target_id=str(target.id),
        reason=decision.reason,
    )
    return {
        "status": "deferred",
        "reason": decision.reason,
        "retry_at": target.next_attempt_at.isoformat(),
        "detail": decision.detail,
    }


async def _fail(
    session: AsyncSession, target: PostTarget, error: PlatformError
) -> dict[str, object]:
    target.last_error_class = error.error_class
    target.last_error_message = error.message
    target.claimed_at = None
    target.claim_id = None

    if error.is_deferrable:
        retry_at = next_attempt_at(
            error,
            target.attempt_count,
            settings.publish_backoff_base_seconds,
            settings.publish_backoff_max_seconds,
        )
        target.status = TargetStatus.SCHEDULED
        target.next_attempt_at = retry_at
        target.defer_reason = error.message
        await _emit(target, "publish.deferred", {"reason": error.message})
        return {"status": "deferred", "reason": error.message}

    exhausted = target.attempt_count >= settings.publish_max_attempts
    if error.is_terminal or exhausted:
        target.status = TargetStatus.FAILED
        target.next_attempt_at = None

        if error.should_disconnect_account:
            account = await session.get(SocialAccount, target.social_account_id)
            if account is not None:
                account.health = AccountHealth.NEEDS_RECONNECT
                account.health_detail = error.message

        session.add(
            Notification(
                workspace_id=target.workspace_id,
                kind=NotificationKind.PUBLISH_FAILED,
                title=f"{target.platform.value} publish failed",
                body=error.message[:1000],
                link=f"/posts/{target.post_id}",
                severity="critical",
                dedupe_key=f"publish_failed:{target.id}",
            )
        )
        await _sync_post_status(session, target)
        await _emit(
            target,
            "publish.failed",
            {"error": error.message, "error_class": error.error_class.value},
        )
        logger.warning(
            "publish_failed",
            platform=target.platform.value,
            target_id=str(target.id),
            error_class=error.error_class.value,
            error=error.message,
            attempts=target.attempt_count,
        )
        return {"status": "failed", "error": error.message}

    retry_at = next_attempt_at(
        error,
        target.attempt_count,
        settings.publish_backoff_base_seconds,
        settings.publish_backoff_max_seconds,
    )
    target.status = TargetStatus.SCHEDULED
    target.next_attempt_at = retry_at
    await _emit(
        target,
        "publish.retrying",
        {"error": error.message, "attempt": target.attempt_count},
    )
    return {
        "status": "retrying",
        "attempt": target.attempt_count,
        "retry_at": retry_at.isoformat() if retry_at else None,
    }


async def _sync_post_status(session: AsyncSession, target: PostTarget) -> None:
    post = await session.scalar(
        select(Post).where(Post.id == target.post_id).options(selectinload(Post.targets))
    )
    if post is None:
        return
    new_status = post_service.rollup_status(post)
    if new_status != post.status:
        post.status = new_status
    if new_status is PostStatus.PUBLISHED and post.published_at is None:
        published = [t.published_at for t in post.targets if t.published_at]
        post.published_at = max(published) if published else datetime.now(UTC)


async def retry_target(session: AsyncSession, target: PostTarget) -> PostTarget:
    if target.status is not TargetStatus.FAILED:
        from app.core.errors import ConflictError

        raise ConflictError("Only a failed target can be retried")
    target.status = TargetStatus.SCHEDULED
    target.scheduled_at = datetime.now(UTC)
    target.next_attempt_at = None
    target.attempt_count = 0
    target.last_error_class = None
    target.last_error_message = None
    target.defer_reason = None
    return target
