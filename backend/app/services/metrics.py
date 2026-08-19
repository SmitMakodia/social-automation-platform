from __future__ import annotations

import math
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import Date, cast, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.log import get_logger
from app.models.connections import SocialAccount
from app.models.content import PostTarget
from app.models.enums import AccountHealth, Platform, TargetStatus
from app.models.telemetry import (
    AccountMetricSnapshot,
    MetricRollupDaily,
    MetricSnapshot,
)
from app.platforms import registry
from app.platforms.base import PlatformError
from app.services import tokens as token_service

logger = get_logger("metrics")

COLLECTION_WINDOWS_HOURS = (1, 3, 6, 12, 24, 48, 72, 168, 336, 720)
MIN_SAMPLES_FOR_RECOMMENDATION = 4
WILSON_Z = 1.96


def wilson_lower_bound(successes: float, trials: float, z: float = WILSON_Z) -> float:
    if trials <= 0:
        return 0.0
    phat = successes / trials
    denominator = 1 + z * z / trials
    centre = phat + z * z / (2 * trials)
    margin = z * math.sqrt((phat * (1 - phat) + z * z / (4 * trials)) / trials)
    return max(0.0, (centre - margin) / denominator)


def due_for_collection(published_at: datetime, last_captured: datetime | None) -> bool:
    if published_at is None:
        return False
    age_hours = (datetime.now(UTC) - published_at).total_seconds() / 3600
    if age_hours > max(COLLECTION_WINDOWS_HOURS):
        return False
    if last_captured is None:
        return True
    since_last = (datetime.now(UTC) - last_captured).total_seconds() / 3600
    for window in COLLECTION_WINDOWS_HOURS:
        if age_hours >= window and last_captured < published_at + timedelta(hours=window):
            return True
    return since_last >= 24


async def collect_for_account(
    session: AsyncSession, account: SocialAccount, *, limit: int = 100
) -> dict[str, int]:
    if not account.is_enabled or account.health in {
        AccountHealth.NEEDS_RECONNECT,
        AccountHealth.REVOKED,
    }:
        return {"collected": 0, "skipped": 0}

    adapter = registry.adapter_for(account.platform)
    try:
        bundle = await token_service.usable_bundle(session, account)
    except PlatformError:
        return {"collected": 0, "skipped": 0}

    cutoff = datetime.now(UTC) - timedelta(hours=max(COLLECTION_WINDOWS_HOURS))
    targets = (
        await session.scalars(
            select(PostTarget)
            .where(
                PostTarget.social_account_id == account.id,
                PostTarget.status == TargetStatus.PUBLISHED,
                PostTarget.external_post_id.is_not(None),
                PostTarget.published_at >= cutoff,
            )
            .order_by(PostTarget.published_at.desc())
            .limit(limit)
        )
    ).all()

    last_seen = dict(
        (
            await session.execute(
                select(MetricSnapshot.post_target_id, func.max(MetricSnapshot.captured_at))
                .where(MetricSnapshot.post_target_id.in_([t.id for t in targets] or [uuid.uuid4()]))
                .group_by(MetricSnapshot.post_target_id)
            )
        ).all()
    )

    collected = 0
    skipped = 0
    rows: list[dict] = []

    for target in targets:
        if not due_for_collection(target.published_at, last_seen.get(target.id)):
            skipped += 1
            continue
        try:
            sample = await adapter.fetch_post_metrics(bundle, target.external_post_id)
        except PlatformError as exc:
            logger.warning(
                "metric_fetch_failed",
                platform=account.platform.value,
                target_id=str(target.id),
                error=exc.message,
            )
            continue

        hours = int((sample.captured_at - target.published_at).total_seconds() / 3600)
        rows.append(
            {
                "post_target_id": target.id,
                "workspace_id": target.workspace_id,
                "social_account_id": account.id,
                "platform": account.platform,
                "captured_at": sample.captured_at,
                "impressions": sample.impressions,
                "reach": sample.reach,
                "likes": sample.likes,
                "comments": sample.comments,
                "shares": sample.shares,
                "saves": sample.saves,
                "clicks": sample.clicks,
                "video_views": sample.video_views,
                "watch_time_ms": sample.watch_time_ms,
                "engagement_rate": sample.engagement_rate(),
                "hours_since_publish": max(0, hours),
                "raw": sample.raw,
            }
        )
        collected += 1

    if rows:
        statement = pg_insert(MetricSnapshot).values(rows)
        await session.execute(
            statement.on_conflict_do_nothing(
                index_elements=["post_target_id", "captured_at"]
            )
        )

    try:
        account_sample = await adapter.fetch_account_metrics(bundle, account.external_id)
        await session.execute(
            pg_insert(AccountMetricSnapshot)
            .values(
                social_account_id=account.id,
                workspace_id=account.workspace_id,
                platform=account.platform,
                captured_at=account_sample.captured_at,
                followers=account_sample.followers,
                following=account_sample.following,
                profile_views=account_sample.profile_views,
                impressions=account_sample.impressions,
                reach=account_sample.reach,
                raw=account_sample.raw,
            )
            .on_conflict_do_nothing(index_elements=["social_account_id", "captured_at"])
        )
    except PlatformError:
        pass

    account.last_metrics_sync_at = datetime.now(UTC)
    return {"collected": collected, "skipped": skipped}


async def refresh_rollups(
    session: AsyncSession, *, workspace_id: uuid.UUID | None = None, days: int = 60
) -> int:
    since = datetime.now(UTC) - timedelta(days=days)

    latest = (
        select(
            MetricSnapshot.post_target_id.label("target_id"),
            func.max(MetricSnapshot.captured_at).label("captured_at"),
        )
        .where(MetricSnapshot.captured_at >= since)
        .group_by(MetricSnapshot.post_target_id)
        .subquery()
    )

    statement = (
        select(
            PostTarget.workspace_id,
            PostTarget.social_account_id,
            PostTarget.platform,
            cast(PostTarget.published_at, Date).label("day"),
            func.count(PostTarget.id),
            func.coalesce(func.sum(MetricSnapshot.impressions), 0),
            func.coalesce(func.sum(MetricSnapshot.reach), 0),
            func.coalesce(func.sum(MetricSnapshot.likes), 0),
            func.coalesce(func.sum(MetricSnapshot.comments), 0),
            func.coalesce(func.sum(MetricSnapshot.shares), 0),
            func.coalesce(func.sum(MetricSnapshot.saves), 0),
            func.coalesce(func.sum(MetricSnapshot.clicks), 0),
            func.coalesce(func.sum(MetricSnapshot.video_views), 0),
        )
        .select_from(PostTarget)
        .join(
            latest,
            latest.c.target_id == PostTarget.id,
        )
        .join(
            MetricSnapshot,
            (MetricSnapshot.post_target_id == latest.c.target_id)
            & (MetricSnapshot.captured_at == latest.c.captured_at),
        )
        .where(
            PostTarget.status == TargetStatus.PUBLISHED,
            PostTarget.published_at >= since,
        )
        .group_by(
            PostTarget.workspace_id,
            PostTarget.social_account_id,
            PostTarget.platform,
            cast(PostTarget.published_at, Date),
        )
    )
    if workspace_id is not None:
        statement = statement.where(PostTarget.workspace_id == workspace_id)

    rows = (await session.execute(statement)).all()

    failed_statement = (
        select(
            PostTarget.social_account_id,
            cast(PostTarget.scheduled_at, Date).label("day"),
            func.count(PostTarget.id),
        )
        .where(PostTarget.status == TargetStatus.FAILED, PostTarget.scheduled_at >= since)
        .group_by(PostTarget.social_account_id, cast(PostTarget.scheduled_at, Date))
    )
    if workspace_id is not None:
        failed_statement = failed_statement.where(PostTarget.workspace_id == workspace_id)
    failures = {
        (account_id, day): count
        for account_id, day, count in (await session.execute(failed_statement)).all()
    }

    follower_statement = select(
        AccountMetricSnapshot.social_account_id,
        cast(AccountMetricSnapshot.captured_at, Date).label("day"),
        func.max(AccountMetricSnapshot.followers),
    ).where(AccountMetricSnapshot.captured_at >= since)
    if workspace_id is not None:
        follower_statement = follower_statement.where(
            AccountMetricSnapshot.workspace_id == workspace_id
        )
    follower_statement = follower_statement.group_by(
        AccountMetricSnapshot.social_account_id, cast(AccountMetricSnapshot.captured_at, Date)
    )
    followers = {
        (account_id, day): count
        for account_id, day, count in (await session.execute(follower_statement)).all()
    }

    written = 0
    payload: list[dict] = []
    for row in rows:
        (
            ws_id,
            account_id,
            platform,
            day,
            posts,
            impressions,
            reach,
            likes,
            comments,
            shares,
            saves,
            clicks,
            video_views,
        ) = row
        engaged = likes + comments + shares + saves + clicks
        denominator = reach or impressions
        follower_today = followers.get((account_id, day), 0)
        follower_yesterday = followers.get((account_id, day - timedelta(days=1)), follower_today)

        payload.append(
            {
                "workspace_id": ws_id,
                "social_account_id": account_id,
                "platform": platform,
                "day": day,
                "posts_published": posts,
                "posts_failed": failures.get((account_id, day), 0),
                "impressions": impressions,
                "reach": reach,
                "likes": likes,
                "comments": comments,
                "shares": shares,
                "saves": saves,
                "clicks": clicks,
                "video_views": video_views,
                "followers": follower_today,
                "follower_delta": follower_today - follower_yesterday,
                "engagement_rate": round(engaged / denominator, 6) if denominator else 0,
                "refreshed_at": datetime.now(UTC),
            }
        )
        written += 1

    if payload:
        statement = pg_insert(MetricRollupDaily).values(payload)
        await session.execute(
            statement.on_conflict_do_update(
                index_elements=["social_account_id", "day"],
                set_={
                    column: statement.excluded[column]
                    for column in (
                        "posts_published",
                        "posts_failed",
                        "impressions",
                        "reach",
                        "likes",
                        "comments",
                        "shares",
                        "saves",
                        "clicks",
                        "video_views",
                        "followers",
                        "follower_delta",
                        "engagement_rate",
                        "refreshed_at",
                    )
                },
            )
        )
    return written


@dataclass(slots=True)
class TimeSlot:
    weekday: int
    hour: int
    samples: int
    mean_engagement_rate: float
    score: float
    confident: bool


async def best_times(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    platform: Platform | None = None,
    account_id: uuid.UUID | None = None,
    timezone_name: str = "UTC",
    days: int = 120,
) -> list[TimeSlot]:
    from zoneinfo import ZoneInfo

    zone = ZoneInfo(timezone_name)
    since = datetime.now(UTC) - timedelta(days=days)

    latest = (
        select(
            MetricSnapshot.post_target_id.label("target_id"),
            func.max(MetricSnapshot.captured_at).label("captured_at"),
        )
        .group_by(MetricSnapshot.post_target_id)
        .subquery()
    )

    statement = (
        select(
            PostTarget.published_at,
            MetricSnapshot.engagement_rate,
            MetricSnapshot.reach,
            MetricSnapshot.impressions,
        )
        .select_from(PostTarget)
        .join(latest, latest.c.target_id == PostTarget.id)
        .join(
            MetricSnapshot,
            (MetricSnapshot.post_target_id == latest.c.target_id)
            & (MetricSnapshot.captured_at == latest.c.captured_at),
        )
        .where(
            PostTarget.workspace_id == workspace_id,
            PostTarget.status == TargetStatus.PUBLISHED,
            PostTarget.published_at >= since,
        )
    )
    if platform is not None:
        statement = statement.where(PostTarget.platform == platform)
    if account_id is not None:
        statement = statement.where(PostTarget.social_account_id == account_id)

    buckets: dict[tuple[int, int], list[float]] = {}
    for published_at, rate, _reach, _impressions in (await session.execute(statement)).all():
        if published_at is None:
            continue
        local = published_at.astimezone(zone)
        key = (local.weekday(), local.hour)
        buckets.setdefault(key, []).append(float(rate or 0))

    slots: list[TimeSlot] = []
    for (weekday, hour), values in buckets.items():
        samples = len(values)
        mean = sum(values) / samples
        successes = sum(values)
        slots.append(
            TimeSlot(
                weekday=weekday,
                hour=hour,
                samples=samples,
                mean_engagement_rate=round(mean, 6),
                score=round(wilson_lower_bound(successes, samples), 6),
                confident=samples >= MIN_SAMPLES_FOR_RECOMMENDATION,
            )
        )

    slots.sort(key=lambda slot: (slot.confident, slot.score), reverse=True)
    return slots


def _self_check() -> None:
    assert wilson_lower_bound(0, 0) == 0.0
    assert wilson_lower_bound(0, 10) == 0.0

    one_lucky = wilson_lower_bound(0.9, 1)
    many_steady = wilson_lower_bound(0.5 * 40, 40)
    assert many_steady > one_lucky, (
        "a single lucky post must not outrank a consistently good slot"
    )

    assert wilson_lower_bound(5, 10) < 0.5
    assert wilson_lower_bound(500, 1000) > wilson_lower_bound(5, 10)

    now = datetime.now(UTC)
    assert due_for_collection(now - timedelta(minutes=30), None) is True
    assert due_for_collection(now - timedelta(days=90), None) is False
    published = now - timedelta(hours=4)
    assert due_for_collection(published, published + timedelta(minutes=30)) is True
    assert due_for_collection(published, published + timedelta(hours=3, minutes=30)) is False
    assert due_for_collection(now - timedelta(minutes=10), now - timedelta(minutes=5)) is False
    assert due_for_collection(now - timedelta(days=10), now - timedelta(days=2)) is True

    print("metrics self-check passed")


if __name__ == "__main__":
    _self_check()
