from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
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

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.ids import uuid7
from app.models.enums import AiKind, NotificationKind, Platform, SheetSyncMode, pg_enum


class WebhookEvent(Base):
    __tablename__ = "webhook_events"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), primary_key=True, server_default=func.now()
    )
    platform: Mapped[Platform] = mapped_column(pg_enum(Platform, "platform"), nullable=False)
    external_event_id: Mapped[str] = mapped_column(String(200), nullable=False)
    topic: Mapped[str] = mapped_column(String(80), nullable=False)
    signature_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    process_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "platform", "external_event_id", name="uq_webhook_events_platform_external_event_id"
        ),
        Index("ix_webhook_events_received_at_brin", "received_at", postgresql_using="brin"),
        Index(
            "ix_webhook_events_unprocessed",
            "received_at",
            postgresql_where="processed_at IS NULL",
        ),
    )


class ApiUsageLedger(Base):
    __tablename__ = "api_usage_ledger"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), primary_key=True, server_default=func.now()
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    social_account_id: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    platform: Mapped[Platform] = mapped_column(pg_enum(Platform, "platform"), nullable=False)
    operation: Mapped[str] = mapped_column(String(80), nullable=False)
    units: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    monetary_cost_usd: Mapped[float] = mapped_column(Numeric(12, 6), nullable=False, default=0)
    billing_period: Mapped[str] = mapped_column(String(7), nullable=False)
    metadata_json: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )

    __table_args__ = (
        Index(
            "ix_api_usage_ledger_workspace_id_platform_billing_period",
            "workspace_id",
            "platform",
            "billing_period",
        ),
        Index("ix_api_usage_ledger_occurred_at_brin", "occurred_at", postgresql_using="brin"),
    )


class AiGeneration(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "ai_generations"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    kind: Mapped[AiKind] = mapped_column(pg_enum(AiKind, "ai_kind"), nullable=False)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    model: Mapped[str] = mapped_column(String(80), nullable=False)
    prompt_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cost_usd: Mapped[float] = mapped_column(Numeric(12, 6), nullable=False, default=0)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    was_cached: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    billing_period: Mapped[str] = mapped_column(String(7), nullable=False)
    output: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")

    __table_args__ = (
        Index("ix_ai_generations_workspace_id_prompt_hash", "workspace_id", "prompt_hash"),
        Index("ix_ai_generations_workspace_id_billing_period", "workspace_id", "billing_period"),
    )


class SheetBinding(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "sheet_bindings"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    spreadsheet_id: Mapped[str] = mapped_column(String(120), nullable=False)
    sheet_name: Mapped[str] = mapped_column(String(120), nullable=False)
    header_row: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    column_map: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    default_account_ids: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    mode: Mapped[SheetSyncMode] = mapped_column(
        pg_enum(SheetSyncMode, "sheet_sync_mode"),
        nullable=False,
        default=SheetSyncMode.IMPORT_ONCE,
    )
    last_row_synced: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")

    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "spreadsheet_id",
            "sheet_name",
            name="uq_sheet_bindings_workspace_id_spreadsheet_id_sheet_name",
        ),
    )


class Setting(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "settings"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    key: Mapped[str] = mapped_column(String(120), nullable=False)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    is_secret: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    secret_fingerprint: Mapped[str | None] = mapped_column(String(16), nullable=True)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")

    __table_args__ = (
        UniqueConstraint("workspace_id", "key", name="uq_settings_workspace_id_key"),
    )


class Notification(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "notifications"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    kind: Mapped[NotificationKind] = mapped_column(
        pg_enum(NotificationKind, "notification_kind"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    link: Mapped[str | None] = mapped_column(String(400), nullable=True)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="info")
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dedupe_key: Mapped[str | None] = mapped_column(String(160), nullable=True)

    __table_args__ = (
        Index(
            "ix_notifications_workspace_id_user_id_created_at",
            "workspace_id",
            "user_id",
            "created_at",
        ),
        Index(
            "ix_notifications_unread",
            "workspace_id",
            "created_at",
            postgresql_where="read_at IS NULL",
        ),
        UniqueConstraint(
            "workspace_id", "dedupe_key", name="uq_notifications_workspace_id_dedupe_key"
        ),
    )


class RateLimitState(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "rate_limit_state"

    social_account_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("social_accounts.id", ondelete="CASCADE"), nullable=False
    )
    bucket: Mapped[str] = mapped_column(String(60), nullable=False)
    used: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    quota: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    window_resets_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")

    __table_args__ = (
        UniqueConstraint(
            "social_account_id", "bucket", name="uq_rate_limit_state_social_account_id_bucket"
        ),
    )
