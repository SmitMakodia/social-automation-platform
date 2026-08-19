from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.ids import uuid7
from app.models.enums import ErrorClass, Platform, pg_enum


class PublishAttempt(Base):
    __tablename__ = "publish_attempts"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), primary_key=True, server_default=func.now()
    )
    post_target_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("post_targets.id", ondelete="CASCADE"), nullable=False
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    platform: Mapped[Platform] = mapped_column(pg_enum(Platform, "platform"), nullable=False)
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False)
    step: Mapped[str] = mapped_column(String(60), nullable=False, default="publish")
    succeeded: Mapped[bool] = mapped_column(nullable=False, default=False)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_class: Mapped[ErrorClass | None] = mapped_column(
        pg_enum(ErrorClass, "error_class"), nullable=True
    )
    error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    request_snapshot: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    response_snapshot: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    retry_after_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)

    __table_args__ = (
        Index("ix_publish_attempts_post_target_id_created_at", "post_target_id", "created_at"),
        Index(
            "ix_publish_attempts_created_at_brin",
            "created_at",
            postgresql_using="brin",
        ),
        Index(
            "ix_publish_attempts_workspace_id_error_class",
            "workspace_id",
            "error_class",
            postgresql_where="error_class IS NOT NULL",
        ),
    )


class MetricSnapshot(Base):
    __tablename__ = "metric_snapshots"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), primary_key=True, server_default=func.now()
    )
    post_target_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("post_targets.id", ondelete="CASCADE"), nullable=False
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    social_account_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    platform: Mapped[Platform] = mapped_column(pg_enum(Platform, "platform"), nullable=False)

    impressions: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    reach: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    likes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    comments: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    shares: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    saves: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    clicks: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    video_views: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    watch_time_ms: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    engagement_rate: Mapped[float] = mapped_column(Numeric(9, 6), nullable=False, default=0)
    hours_since_publish: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    raw: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")

    __table_args__ = (
        UniqueConstraint(
            "post_target_id",
            "captured_at",
            name="uq_metric_snapshots_post_target_id_captured_at",
        ),
        Index("ix_metric_snapshots_post_target_id_captured_at", "post_target_id", "captured_at"),
        Index("ix_metric_snapshots_captured_at_brin", "captured_at", postgresql_using="brin"),
        Index(
            "ix_metric_snapshots_workspace_id_platform_captured_at",
            "workspace_id",
            "platform",
            "captured_at",
        ),
    )


class AccountMetricSnapshot(Base):
    __tablename__ = "account_metric_snapshots"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), primary_key=True, server_default=func.now()
    )
    social_account_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("social_accounts.id", ondelete="CASCADE"), nullable=False
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    platform: Mapped[Platform] = mapped_column(pg_enum(Platform, "platform"), nullable=False)

    followers: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    following: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    profile_views: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    impressions: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    reach: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    raw: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")

    __table_args__ = (
        UniqueConstraint(
            "social_account_id",
            "captured_at",
            name="uq_account_metric_snapshots_social_account_id_captured_at",
        ),
        Index("ix_account_metric_snapshots_captured_at_brin", "captured_at", postgresql_using="brin"),
    )


class MetricRollupDaily(Base):
    __tablename__ = "metric_rollups_daily"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    social_account_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("social_accounts.id", ondelete="CASCADE"), nullable=False
    )
    platform: Mapped[Platform] = mapped_column(pg_enum(Platform, "platform"), nullable=False)
    day: Mapped[date] = mapped_column(Date, nullable=False)

    posts_published: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    posts_failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    impressions: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    reach: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    likes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    comments: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    shares: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    saves: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    clicks: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    video_views: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    followers: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    follower_delta: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    engagement_rate: Mapped[float] = mapped_column(Numeric(9, 6), nullable=False, default=0)
    refreshed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint(
            "social_account_id", "day", name="uq_metric_rollups_daily_social_account_id_day"
        ),
        Index("ix_metric_rollups_daily_workspace_id_day", "workspace_id", "day"),
        Index("ix_metric_rollups_daily_workspace_id_platform_day", "workspace_id", "platform", "day"),
    )
