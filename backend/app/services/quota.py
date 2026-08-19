from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.log import get_logger
from app.models.connections import SocialAccount
from app.models.enums import Platform
from app.models.operations import ApiUsageLedger, RateLimitState
from app.platforms.base import QuotaSnapshot
from app.platforms.capabilities import estimate_cost, manifest_for

logger = get_logger("quota")


def billing_period(moment: datetime | None = None) -> str:
    return (moment or datetime.now(UTC)).strftime("%Y-%m")


@dataclass(slots=True)
class QuotaDecision:
    allowed: bool
    reason: str | None = None
    retry_at: datetime | None = None
    detail: dict[str, object] | None = None

    @classmethod
    def ok(cls) -> QuotaDecision:
        return cls(allowed=True)

    @classmethod
    def deny(
        cls, reason: str, retry_at: datetime | None = None, **detail: object
    ) -> QuotaDecision:
        return cls(allowed=False, reason=reason, retry_at=retry_at, detail=detail or None)


def _next_midnight_utc() -> datetime:
    now = datetime.now(UTC)
    return (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)


def _next_month_start() -> datetime:
    now = datetime.now(UTC)
    year, month = (now.year + 1, 1) if now.month == 12 else (now.year, now.month + 1)
    return datetime(year, month, 1, tzinfo=UTC)


async def monthly_spend_usd(
    session: AsyncSession, *, workspace_id: uuid.UUID, platform: Platform
) -> float:
    total = await session.scalar(
        select(func.coalesce(func.sum(ApiUsageLedger.monetary_cost_usd), 0)).where(
            ApiUsageLedger.workspace_id == workspace_id,
            ApiUsageLedger.platform == platform,
            ApiUsageLedger.billing_period == billing_period(),
        )
    )
    return float(total or 0)


async def daily_units(
    session: AsyncSession, *, workspace_id: uuid.UUID, platform: Platform
) -> int:
    since = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    total = await session.scalar(
        select(func.coalesce(func.sum(ApiUsageLedger.units), 0)).where(
            ApiUsageLedger.workspace_id == workspace_id,
            ApiUsageLedger.platform == platform,
            ApiUsageLedger.occurred_at >= since,
        )
    )
    return int(total or 0)


async def check_publish(
    session: AsyncSession,
    *,
    account: SocialAccount,
    body: str,
    live_snapshot: QuotaSnapshot | None = None,
) -> QuotaDecision:
    manifest = manifest_for(account.platform)

    if live_snapshot is not None and not live_snapshot.has_room_for(1):
        return QuotaDecision.deny(
            f"{manifest.label} daily publish limit reached "
            f"({live_snapshot.used} of {live_snapshot.quota})",
            retry_at=live_snapshot.resets_at or _next_midnight_utc(),
            used=live_snapshot.used,
            quota=live_snapshot.quota,
            bucket=live_snapshot.bucket,
        )

    if manifest.cost.model == "per_action":
        credentials = settings.platform_credentials(account.platform.value)
        budget = float(credentials.extra.get("monthly_budget_usd", 0) or 0)
        if budget > 0:
            spent = await monthly_spend_usd(
                session, workspace_id=account.workspace_id, platform=account.platform
            )
            cost = estimate_cost(account.platform, body)
            if spent + cost > budget:
                return QuotaDecision.deny(
                    f"{manifest.label} monthly budget would be exceeded "
                    f"(spent ${spent:.2f} of ${budget:.2f}, this post costs ${cost:.2f})",
                    retry_at=_next_month_start(),
                    spent_usd=round(spent, 4),
                    budget_usd=budget,
                    post_cost_usd=cost,
                )

    if manifest.cost.model == "quota_units" and manifest.cost.daily_quota_units:
        used = await daily_units(
            session, workspace_id=account.workspace_id, platform=account.platform
        )
        needed = manifest.cost.quota_units_per_publish
        if used + needed > manifest.cost.daily_quota_units:
            return QuotaDecision.deny(
                f"{manifest.label} daily quota would be exceeded "
                f"({used} of {manifest.cost.daily_quota_units} units used, this upload needs {needed})",
                retry_at=_next_midnight_utc(),
                used_units=used,
                daily_units=manifest.cost.daily_quota_units,
                needed_units=needed,
            )

    return QuotaDecision.ok()


async def record_usage(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID | None,
    platform: Platform,
    operation: str,
    units: int = 1,
    monetary_cost_usd: float = 0.0,
    metadata: dict | None = None,
) -> None:
    session.add(
        ApiUsageLedger(
            workspace_id=workspace_id,
            social_account_id=account_id,
            platform=platform,
            operation=operation,
            units=units,
            monetary_cost_usd=monetary_cost_usd,
            billing_period=billing_period(),
            metadata_json=metadata or {},
        )
    )


async def store_snapshot(
    session: AsyncSession, *, account_id: uuid.UUID, snapshot: QuotaSnapshot
) -> None:
    existing = await session.scalar(
        select(RateLimitState).where(
            RateLimitState.social_account_id == account_id,
            RateLimitState.bucket == snapshot.bucket,
        )
    )
    if existing is None:
        existing = RateLimitState(social_account_id=account_id, bucket=snapshot.bucket)
        session.add(existing)
    existing.used = snapshot.used
    existing.quota = snapshot.quota
    existing.window_resets_at = snapshot.resets_at
    existing.observed_at = datetime.now(UTC)
    existing.detail = snapshot.detail


async def workspace_cost_summary(
    session: AsyncSession, *, workspace_id: uuid.UUID
) -> list[dict[str, object]]:
    rows = (
        await session.execute(
            select(
                ApiUsageLedger.platform,
                func.sum(ApiUsageLedger.units),
                func.sum(ApiUsageLedger.monetary_cost_usd),
                func.count(),
            )
            .where(
                ApiUsageLedger.workspace_id == workspace_id,
                ApiUsageLedger.billing_period == billing_period(),
            )
            .group_by(ApiUsageLedger.platform)
        )
    ).all()

    summary: list[dict[str, object]] = []
    for platform, units, cost, calls in rows:
        credentials = settings.platform_credentials(platform.value)
        summary.append(
            {
                "platform": platform.value,
                "label": manifest_for(platform).label,
                "units": int(units or 0),
                "cost_usd": round(float(cost or 0), 4),
                "calls": int(calls or 0),
                "budget_usd": float(credentials.extra.get("monthly_budget_usd", 0) or 0),
                "billing_period": billing_period(),
            }
        )
    return summary


def _self_check() -> None:
    today = date.today()
    assert billing_period(datetime(2026, 3, 9, tzinfo=UTC)) == "2026-03"
    assert billing_period(datetime(2026, 12, 31, tzinfo=UTC)) == "2026-12"
    assert len(billing_period()) == 7

    december = datetime(2026, 12, 15, tzinfo=UTC)
    assert december.month == 12
    ok = QuotaDecision.ok()
    assert ok.allowed and ok.reason is None

    denied = QuotaDecision.deny("no room", used=5)
    assert denied.allowed is False
    assert denied.detail == {"used": 5}

    assert _next_midnight_utc() > datetime.now(UTC)
    assert _next_month_start() > datetime.now(UTC)
    assert _next_month_start().day == 1
    assert today.year >= 2026

    print("quota self-check passed")


if __name__ == "__main__":
    _self_check()
