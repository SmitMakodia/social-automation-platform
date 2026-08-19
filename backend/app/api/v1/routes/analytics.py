from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Query
from sqlalchemy import Date, cast, func, select

from app.api.deps import DbSession, Workspace_
from app.core.rbac import Permission
from app.models.connections import SocialAccount
from app.models.content import Post, PostTarget
from app.models.conversations import Conversation, Message
from app.models.enums import (
    ErrorClass,
    MessageDirection,
    Platform,
    SentBy,
    TargetStatus,
)
from app.models.media import PostMedia
from app.models.telemetry import (
    AccountMetricSnapshot,
    MetricRollupDaily,
    MetricSnapshot,
    PublishAttempt,
)
from app.platforms.capabilities import manifest_for
from app.services import metrics as metrics_service
from app.services import quota as quota_service

router = APIRouter(prefix="/analytics", tags=["analytics"])

RANGE_DAYS = {"7d": 7, "30d": 30, "90d": 90, "365d": 365, "mtd": 0}


def _window(range_key: str, start: date | None, end: date | None) -> tuple[date, date]:
    today = datetime.now(UTC).date()
    if start and end:
        return start, end
    if range_key == "mtd":
        return today.replace(day=1), today
    days = RANGE_DAYS.get(range_key, 30)
    return today - timedelta(days=days - 1), today


def _delta(current: float, previous: float) -> dict[str, Any]:
    if previous == 0:
        return {"absolute": round(current, 4), "percent": None, "direction": "flat" if current == 0 else "up"}
    change = (current - previous) / previous
    return {
        "absolute": round(current - previous, 4),
        "percent": round(change * 100, 2),
        "direction": "up" if change > 0.001 else "down" if change < -0.001 else "flat",
    }


async def _totals(
    session: DbSession, workspace_id: uuid.UUID, start: date, end: date, platform: Platform | None
) -> dict[str, float]:
    statement = select(
        func.coalesce(func.sum(MetricRollupDaily.posts_published), 0),
        func.coalesce(func.sum(MetricRollupDaily.posts_failed), 0),
        func.coalesce(func.sum(MetricRollupDaily.impressions), 0),
        func.coalesce(func.sum(MetricRollupDaily.reach), 0),
        func.coalesce(func.sum(MetricRollupDaily.likes), 0),
        func.coalesce(func.sum(MetricRollupDaily.comments), 0),
        func.coalesce(func.sum(MetricRollupDaily.shares), 0),
        func.coalesce(func.sum(MetricRollupDaily.saves), 0),
        func.coalesce(func.sum(MetricRollupDaily.clicks), 0),
        func.coalesce(func.sum(MetricRollupDaily.video_views), 0),
        func.coalesce(func.sum(MetricRollupDaily.follower_delta), 0),
    ).where(
        MetricRollupDaily.workspace_id == workspace_id,
        MetricRollupDaily.day >= start,
        MetricRollupDaily.day <= end,
    )
    if platform is not None:
        statement = statement.where(MetricRollupDaily.platform == platform)

    row = (await session.execute(statement)).one()
    keys = (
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
        "follower_delta",
    )
    totals = {key: float(value or 0) for key, value in zip(keys, row, strict=True)}
    engaged = (
        totals["likes"] + totals["comments"] + totals["shares"] + totals["saves"] + totals["clicks"]
    )
    denominator = totals["reach"] or totals["impressions"]
    totals["engagements"] = engaged
    totals["engagement_rate"] = round(engaged / denominator, 6) if denominator else 0.0
    return totals


@router.get("/overview")
async def overview(
    session: DbSession,
    context: Workspace_,
    range_key: str = Query(default="30d", alias="range"),
    start: date | None = None,
    end: date | None = None,
    platform: Platform | None = None,
) -> dict[str, Any]:
    context.require(Permission.ANALYTICS_READ)
    window_start, window_end = _window(range_key, start, end)
    span = (window_end - window_start).days + 1
    previous_start = window_start - timedelta(days=span)
    previous_end = window_start - timedelta(days=1)

    current = await _totals(session, context.workspace_id, window_start, window_end, platform)
    previous = await _totals(session, context.workspace_id, previous_start, previous_end, platform)

    followers = await session.scalar(
        select(func.coalesce(func.sum(MetricRollupDaily.followers), 0)).where(
            MetricRollupDaily.workspace_id == context.workspace_id,
            MetricRollupDaily.day == window_end,
        )
    )

    scheduled = await session.scalar(
        select(func.count())
        .select_from(PostTarget)
        .where(
            PostTarget.workspace_id == context.workspace_id,
            PostTarget.status == TargetStatus.SCHEDULED,
        )
    )
    failed_now = await session.scalar(
        select(func.count())
        .select_from(PostTarget)
        .where(
            PostTarget.workspace_id == context.workspace_id,
            PostTarget.status == TargetStatus.FAILED,
        )
    )
    open_conversations = await session.scalar(
        select(func.count())
        .select_from(Conversation)
        .where(
            Conversation.workspace_id == context.workspace_id,
            Conversation.status == "open",
        )
    )

    metrics = [
        ("reach", "Reach"),
        ("impressions", "Impressions"),
        ("engagements", "Engagements"),
        ("engagement_rate", "Engagement rate"),
        ("posts_published", "Posts published"),
        ("clicks", "Link clicks"),
    ]
    tiles = [
        {
            "key": key,
            "label": label,
            "value": current[key],
            "previous": previous[key],
            "delta": _delta(current[key], previous[key]),
            "format": "percent" if key == "engagement_rate" else "number",
        }
        for key, label in metrics
    ]

    return {
        "range": {"start": window_start.isoformat(), "end": window_end.isoformat(), "days": span},
        "tiles": tiles,
        "followers": int(followers or 0),
        "follower_delta": int(current["follower_delta"]),
        "scheduled_count": int(scheduled or 0),
        "failed_count": int(failed_now or 0),
        "open_conversations": int(open_conversations or 0),
        "publish_success_rate": (
            round(
                current["posts_published"]
                / (current["posts_published"] + current["posts_failed"]),
                4,
            )
            if (current["posts_published"] + current["posts_failed"])
            else 1.0
        ),
    }


@router.get("/timeseries")
async def timeseries(
    session: DbSession,
    context: Workspace_,
    range_key: str = Query(default="30d", alias="range"),
    start: date | None = None,
    end: date | None = None,
    metric: str = "reach",
    granularity: str = "day",
    by_platform: bool = True,
) -> dict[str, Any]:
    context.require(Permission.ANALYTICS_READ)
    window_start, window_end = _window(range_key, start, end)

    allowed = {
        "reach": MetricRollupDaily.reach,
        "impressions": MetricRollupDaily.impressions,
        "likes": MetricRollupDaily.likes,
        "comments": MetricRollupDaily.comments,
        "shares": MetricRollupDaily.shares,
        "saves": MetricRollupDaily.saves,
        "clicks": MetricRollupDaily.clicks,
        "video_views": MetricRollupDaily.video_views,
        "posts_published": MetricRollupDaily.posts_published,
        "followers": MetricRollupDaily.followers,
    }
    column = allowed.get(metric, MetricRollupDaily.reach)

    if granularity == "week":
        bucket = func.date_trunc("week", cast(MetricRollupDaily.day, Date))
    elif granularity == "month":
        bucket = func.date_trunc("month", cast(MetricRollupDaily.day, Date))
    else:
        bucket = cast(MetricRollupDaily.day, Date)

    columns = [bucket.label("bucket")]
    if by_platform:
        columns.append(MetricRollupDaily.platform)
    columns.append(func.coalesce(func.sum(column), 0))

    statement = (
        select(*columns)
        .where(
            MetricRollupDaily.workspace_id == context.workspace_id,
            MetricRollupDaily.day >= window_start,
            MetricRollupDaily.day <= window_end,
        )
        .group_by(*columns[:-1])
        .order_by(columns[0])
    )

    rows = (await session.execute(statement)).all()
    points: list[dict[str, Any]] = []
    for row in rows:
        bucket_value = row[0]
        stamp = (
            bucket_value.date().isoformat()
            if isinstance(bucket_value, datetime)
            else bucket_value.isoformat()
        )
        if by_platform:
            points.append(
                {"date": stamp, "series": row[1].value, "value": float(row[2] or 0)}
            )
        else:
            points.append({"date": stamp, "series": "total", "value": float(row[1] or 0)})

    series = sorted({point["series"] for point in points})
    return {
        "metric": metric,
        "granularity": granularity,
        "range": {"start": window_start.isoformat(), "end": window_end.isoformat()},
        "series": [
            {
                "key": name,
                "label": manifest_for(Platform(name)).label if name != "total" else "Total",
                "color_slot": manifest_for(Platform(name)).color_slot if name != "total" else 1,
            }
            for name in series
        ],
        "points": points,
    }


@router.get("/platforms")
async def platform_comparison(
    session: DbSession,
    context: Workspace_,
    range_key: str = Query(default="30d", alias="range"),
    start: date | None = None,
    end: date | None = None,
) -> list[dict[str, Any]]:
    context.require(Permission.ANALYTICS_READ)
    window_start, window_end = _window(range_key, start, end)

    rows = (
        await session.execute(
            select(
                MetricRollupDaily.platform,
                func.coalesce(func.sum(MetricRollupDaily.posts_published), 0),
                func.coalesce(func.sum(MetricRollupDaily.reach), 0),
                func.coalesce(func.sum(MetricRollupDaily.impressions), 0),
                func.coalesce(
                    func.sum(
                        MetricRollupDaily.likes
                        + MetricRollupDaily.comments
                        + MetricRollupDaily.shares
                        + MetricRollupDaily.saves
                        + MetricRollupDaily.clicks
                    ),
                    0,
                ),
                func.coalesce(func.sum(MetricRollupDaily.follower_delta), 0),
                func.coalesce(func.sum(MetricRollupDaily.posts_failed), 0),
            )
            .where(
                MetricRollupDaily.workspace_id == context.workspace_id,
                MetricRollupDaily.day >= window_start,
                MetricRollupDaily.day <= window_end,
            )
            .group_by(MetricRollupDaily.platform)
        )
    ).all()

    result = []
    for platform, posts, reach, impressions, engaged, follower_delta, failed in rows:
        manifest = manifest_for(platform)
        denominator = float(reach or impressions or 0)
        result.append(
            {
                "platform": platform.value,
                "label": manifest.label,
                "color_slot": manifest.color_slot,
                "posts": int(posts or 0),
                "failed": int(failed or 0),
                "reach": int(reach or 0),
                "impressions": int(impressions or 0),
                "engagements": int(engaged or 0),
                "follower_delta": int(follower_delta or 0),
                "engagement_rate": round(float(engaged or 0) / denominator, 6) if denominator else 0,
                "reach_per_post": round(float(reach or 0) / int(posts), 1) if posts else 0,
            }
        )
    result.sort(key=lambda item: item["reach"], reverse=True)
    return result


@router.get("/best-times")
async def best_times(
    session: DbSession,
    context: Workspace_,
    platform: Platform | None = None,
    account_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    context.require(Permission.ANALYTICS_READ)
    slots = await metrics_service.best_times(
        session,
        workspace_id=context.workspace_id,
        platform=platform,
        account_id=account_id,
        timezone_name=context.workspace.timezone,
    )
    confident = [slot for slot in slots if slot.confident]
    return {
        "timezone": context.workspace.timezone,
        "minimum_samples": metrics_service.MIN_SAMPLES_FOR_RECOMMENDATION,
        "has_enough_data": bool(confident),
        "method": (
            "Historical engagement rate per weekday and hour, ranked by a Wilson lower bound "
            "so a single lucky post cannot become a recommendation. This is aggregation, not a model."
        ),
        "recommendations": [
            {
                "weekday": slot.weekday,
                "hour": slot.hour,
                "samples": slot.samples,
                "mean_engagement_rate": slot.mean_engagement_rate,
                "score": slot.score,
            }
            for slot in confident[:5]
        ],
        "grid": [
            {
                "weekday": slot.weekday,
                "hour": slot.hour,
                "samples": slot.samples,
                "value": slot.mean_engagement_rate,
                "score": slot.score,
                "confident": slot.confident,
            }
            for slot in slots
        ],
    }


@router.get("/leaderboard")
async def leaderboard(
    session: DbSession,
    context: Workspace_,
    range_key: str = Query(default="30d", alias="range"),
    limit: int = Query(default=10, ge=1, le=50),
    platform: Platform | None = None,
    sort: str = "engagement_rate",
) -> list[dict[str, Any]]:
    context.require(Permission.ANALYTICS_READ)
    window_start, _ = _window(range_key, None, None)
    since = datetime.combine(window_start, datetime.min.time(), tzinfo=UTC)

    latest = (
        select(
            MetricSnapshot.post_target_id.label("target_id"),
            func.max(MetricSnapshot.captured_at).label("captured_at"),
        )
        .where(MetricSnapshot.workspace_id == context.workspace_id)
        .group_by(MetricSnapshot.post_target_id)
        .subquery()
    )

    statement = (
        select(PostTarget, Post, MetricSnapshot)
        .join(Post, Post.id == PostTarget.post_id)
        .join(latest, latest.c.target_id == PostTarget.id)
        .join(
            MetricSnapshot,
            (MetricSnapshot.post_target_id == latest.c.target_id)
            & (MetricSnapshot.captured_at == latest.c.captured_at),
        )
        .where(
            PostTarget.workspace_id == context.workspace_id,
            PostTarget.status == TargetStatus.PUBLISHED,
            PostTarget.published_at >= since,
        )
    )
    if platform is not None:
        statement = statement.where(PostTarget.platform == platform)

    order_column = {
        "engagement_rate": MetricSnapshot.engagement_rate,
        "reach": MetricSnapshot.reach,
        "impressions": MetricSnapshot.impressions,
        "likes": MetricSnapshot.likes,
        "comments": MetricSnapshot.comments,
    }.get(sort, MetricSnapshot.engagement_rate)

    rows = (
        await session.execute(statement.order_by(order_column.desc()).limit(limit))
    ).all()

    average = await session.scalar(
        select(func.avg(MetricSnapshot.engagement_rate)).where(
            MetricSnapshot.workspace_id == context.workspace_id,
            MetricSnapshot.captured_at >= since,
        )
    )
    baseline = float(average or 0)

    return [
        {
            "post_id": str(post.id),
            "target_id": str(target.id),
            "title": post.title or post.master_body[:80],
            "platform": target.platform.value,
            "color_slot": manifest_for(target.platform).color_slot,
            "permalink": target.permalink,
            "published_at": target.published_at.isoformat() if target.published_at else None,
            "reach": snapshot.reach,
            "impressions": snapshot.impressions,
            "likes": snapshot.likes,
            "comments": snapshot.comments,
            "shares": snapshot.shares,
            "saves": snapshot.saves,
            "clicks": snapshot.clicks,
            "engagement_rate": float(snapshot.engagement_rate),
            "versus_average": (
                round(float(snapshot.engagement_rate) / baseline, 2) if baseline else None
            ),
        }
        for target, post, snapshot in rows
    ]


@router.get("/post-growth/{target_id}")
async def post_growth(
    target_id: uuid.UUID, session: DbSession, context: Workspace_
) -> dict[str, Any]:
    context.require(Permission.ANALYTICS_READ)
    rows = (
        await session.scalars(
            select(MetricSnapshot)
            .where(
                MetricSnapshot.post_target_id == target_id,
                MetricSnapshot.workspace_id == context.workspace_id,
            )
            .order_by(MetricSnapshot.captured_at)
        )
    ).all()

    return {
        "target_id": str(target_id),
        "points": [
            {
                "captured_at": row.captured_at.isoformat(),
                "hours_since_publish": row.hours_since_publish,
                "reach": row.reach,
                "impressions": row.impressions,
                "likes": row.likes,
                "comments": row.comments,
                "shares": row.shares,
                "saves": row.saves,
                "clicks": row.clicks,
                "engagement_rate": float(row.engagement_rate),
            }
            for row in rows
        ],
    }


@router.get("/content-types")
async def content_types(
    session: DbSession,
    context: Workspace_,
    range_key: str = Query(default="90d", alias="range"),
) -> list[dict[str, Any]]:
    context.require(Permission.ANALYTICS_READ)
    window_start, _ = _window(range_key, None, None)
    since = datetime.combine(window_start, datetime.min.time(), tzinfo=UTC)

    latest = (
        select(
            MetricSnapshot.post_target_id.label("target_id"),
            func.max(MetricSnapshot.captured_at).label("captured_at"),
        )
        .where(MetricSnapshot.workspace_id == context.workspace_id)
        .group_by(MetricSnapshot.post_target_id)
        .subquery()
    )

    attachments = (
        select(
            PostMedia.post_target_id.label("target_id"),
            func.count().label("attachment_total"),
        )
        .group_by(PostMedia.post_target_id)
        .subquery()
    )

    rows = (
        await session.execute(
            select(
                attachments.c.attachment_total,
                func.count().label("post_total"),
                func.avg(MetricSnapshot.engagement_rate).label("mean_rate"),
                func.avg(MetricSnapshot.reach).label("mean_reach"),
            )
            .select_from(PostTarget)
            .join(latest, latest.c.target_id == PostTarget.id)
            .join(
                MetricSnapshot,
                (MetricSnapshot.post_target_id == latest.c.target_id)
                & (MetricSnapshot.captured_at == latest.c.captured_at),
            )
            .outerjoin(attachments, attachments.c.target_id == PostTarget.id)
            .where(
                PostTarget.workspace_id == context.workspace_id,
                PostTarget.status == TargetStatus.PUBLISHED,
                PostTarget.published_at >= since,
            )
            .group_by(attachments.c.attachment_total)
        )
    ).all()

    def label_for(total: int) -> str:
        if total == 0:
            return "Text only"
        if total == 1:
            return "Single media"
        return "Carousel"

    buckets: dict[str, dict[str, Any]] = {}
    for attachment_total, post_total, mean_rate, mean_reach in rows:
        name = label_for(int(attachment_total or 0))
        entry = buckets.setdefault(
            name, {"label": name, "posts": 0, "engagement_rate": 0.0, "reach": 0.0}
        )
        entry["posts"] += int(post_total or 0)
        entry["engagement_rate"] = max(entry["engagement_rate"], float(mean_rate or 0))
        entry["reach"] = max(entry["reach"], float(mean_reach or 0))

    return sorted(buckets.values(), key=lambda item: item["posts"], reverse=True)


@router.get("/reliability")
async def reliability(
    session: DbSession,
    context: Workspace_,
    range_key: str = Query(default="30d", alias="range"),
) -> dict[str, Any]:
    context.require(Permission.ANALYTICS_READ)
    window_start, _ = _window(range_key, None, None)
    since = datetime.combine(window_start, datetime.min.time(), tzinfo=UTC)

    status_rows = (
        await session.execute(
            select(PostTarget.status, func.count())
            .where(
                PostTarget.workspace_id == context.workspace_id,
                PostTarget.created_at >= since,
            )
            .group_by(PostTarget.status)
        )
    ).all()

    error_rows = (
        await session.execute(
            select(PublishAttempt.error_class, func.count())
            .where(
                PublishAttempt.workspace_id == context.workspace_id,
                PublishAttempt.created_at >= since,
                PublishAttempt.error_class.is_not(None),
            )
            .group_by(PublishAttempt.error_class)
        )
    ).all()

    latency = (
        await session.execute(
            select(
                func.avg(PublishAttempt.latency_ms),
                func.percentile_cont(0.95).within_group(PublishAttempt.latency_ms),
                func.max(PublishAttempt.latency_ms),
            ).where(
                PublishAttempt.workspace_id == context.workspace_id,
                PublishAttempt.created_at >= since,
                PublishAttempt.succeeded.is_(True),
            )
        )
    ).one()

    retry_rows = (
        await session.execute(
            select(func.avg(PostTarget.attempt_count))
            .where(
                PostTarget.workspace_id == context.workspace_id,
                PostTarget.created_at >= since,
                PostTarget.status == TargetStatus.PUBLISHED,
            )
        )
    ).scalar()

    by_status = {status.value: int(count) for status, count in status_rows}
    published = by_status.get("published", 0)
    failed = by_status.get("failed", 0)

    return {
        "by_status": by_status,
        "success_rate": round(published / (published + failed), 4) if (published + failed) else 1.0,
        "error_classes": [
            {"error_class": klass.value, "count": int(count), "label": klass.value.replace("_", " ")}
            for klass, count in sorted(error_rows, key=lambda r: r[1], reverse=True)
        ],
        "latency_ms": {
            "average": round(float(latency[0] or 0), 1),
            "p95": round(float(latency[1] or 0), 1),
            "max": int(latency[2] or 0),
        },
        "average_attempts_to_publish": round(float(retry_rows or 1), 2),
        "known_error_classes": [klass.value for klass in ErrorClass],
    }


@router.get("/costs")
async def costs(session: DbSession, context: Workspace_) -> dict[str, Any]:
    context.require(Permission.ANALYTICS_READ)
    summary = await quota_service.workspace_cost_summary(
        session, workspace_id=context.workspace_id
    )
    return {
        "billing_period": quota_service.billing_period(),
        "platforms": summary,
        "total_usd": round(sum(item["cost_usd"] for item in summary), 4),
    }


@router.get("/inbox")
async def inbox_analytics(
    session: DbSession,
    context: Workspace_,
    range_key: str = Query(default="30d", alias="range"),
) -> dict[str, Any]:
    context.require(Permission.ANALYTICS_READ)
    window_start, _ = _window(range_key, None, None)
    since = datetime.combine(window_start, datetime.min.time(), tzinfo=UTC)

    sent_rows = (
        await session.execute(
            select(Message.sent_by, func.count())
            .where(
                Message.workspace_id == context.workspace_id,
                Message.direction == MessageDirection.OUTBOUND,
                Message.sent_at >= since,
            )
            .group_by(Message.sent_by)
        )
    ).all()

    response_time = await session.scalar(
        select(func.avg(Conversation.first_response_seconds)).where(
            Conversation.workspace_id == context.workspace_id,
            Conversation.created_at >= since,
            Conversation.first_response_seconds.is_not(None),
        )
    )

    intent_rows = (
        await session.execute(
            select(Conversation.intent, func.count())
            .where(
                Conversation.workspace_id == context.workspace_id,
                Conversation.created_at >= since,
                Conversation.intent.is_not(None),
            )
            .group_by(Conversation.intent)
        )
    ).all()

    by_sender = {sender.value: int(count) for sender, count in sent_rows}
    automated = by_sender.get(SentBy.AUTOMATION.value, 0) + by_sender.get(SentBy.AI.value, 0)
    human = by_sender.get(SentBy.HUMAN.value, 0)
    total = automated + human

    return {
        "messages_sent": by_sender,
        "automated_share": round(automated / total, 4) if total else 0,
        "human_share": round(human / total, 4) if total else 0,
        "average_first_response_seconds": int(response_time or 0),
        "intents": [
            {"intent": intent, "count": int(count)}
            for intent, count in sorted(intent_rows, key=lambda r: r[1], reverse=True)
        ],
    }


@router.get("/audience")
async def audience(
    session: DbSession,
    context: Workspace_,
    range_key: str = Query(default="90d", alias="range"),
) -> dict[str, Any]:
    context.require(Permission.ANALYTICS_READ)
    window_start, window_end = _window(range_key, None, None)

    rows = (
        await session.execute(
            select(
                cast(AccountMetricSnapshot.captured_at, Date),
                AccountMetricSnapshot.platform,
                func.max(AccountMetricSnapshot.followers),
            )
            .where(
                AccountMetricSnapshot.workspace_id == context.workspace_id,
                cast(AccountMetricSnapshot.captured_at, Date) >= window_start,
                cast(AccountMetricSnapshot.captured_at, Date) <= window_end,
            )
            .group_by(cast(AccountMetricSnapshot.captured_at, Date), AccountMetricSnapshot.platform)
            .order_by(cast(AccountMetricSnapshot.captured_at, Date))
        )
    ).all()

    return {
        "points": [
            {"date": day.isoformat(), "series": platform.value, "value": int(followers or 0)}
            for day, platform, followers in rows
        ],
        "series": sorted({platform.value for _, platform, _ in rows}),
    }


@router.get("/accounts")
async def account_breakdown(
    session: DbSession, context: Workspace_, range_key: str = Query(default="30d", alias="range")
) -> list[dict[str, Any]]:
    context.require(Permission.ANALYTICS_READ)
    window_start, window_end = _window(range_key, None, None)

    rows = (
        await session.execute(
            select(
                SocialAccount.id,
                SocialAccount.handle,
                SocialAccount.platform,
                func.coalesce(func.sum(MetricRollupDaily.posts_published), 0),
                func.coalesce(func.sum(MetricRollupDaily.reach), 0),
                func.coalesce(func.sum(MetricRollupDaily.follower_delta), 0),
                func.max(MetricRollupDaily.followers),
            )
            .join(
                MetricRollupDaily,
                MetricRollupDaily.social_account_id == SocialAccount.id,
                isouter=True,
            )
            .where(
                SocialAccount.workspace_id == context.workspace_id,
                (MetricRollupDaily.day.is_(None))
                | (
                    (MetricRollupDaily.day >= window_start)
                    & (MetricRollupDaily.day <= window_end)
                ),
            )
            .group_by(SocialAccount.id, SocialAccount.handle, SocialAccount.platform)
        )
    ).all()

    return [
        {
            "account_id": str(account_id),
            "handle": handle,
            "platform": platform.value,
            "color_slot": manifest_for(platform).color_slot,
            "posts": int(posts or 0),
            "reach": int(reach or 0),
            "follower_delta": int(delta or 0),
            "followers": int(followers or 0),
        }
        for account_id, handle, platform, posts, reach, delta, followers in rows
    ]
