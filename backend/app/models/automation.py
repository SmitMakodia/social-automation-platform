from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    ARRAY,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import (
    AutomationRunStatus,
    AutomationTrigger,
    Platform,
    ScheduleKind,
    pg_enum,
)


class Automation(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "automations"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    trigger: Mapped[AutomationTrigger] = mapped_column(
        pg_enum(AutomationTrigger, "automation_trigger"), nullable=False
    )
    platforms: Mapped[list[str]] = mapped_column(
        ARRAY(String(30)), nullable=False, default=list, server_default="{}"
    )
    social_account_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(PGUUID(as_uuid=True)), nullable=False, default=list, server_default="{}"
    )
    graph: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    dry_run: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")

    cooldown_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=300, server_default="300")
    max_runs_per_contact_per_day: Mapped[int] = mapped_column(
        Integer, nullable=False, default=3, server_default="3"
    )
    max_runs_per_day: Mapped[int] = mapped_column(
        Integer, nullable=False, default=500, server_default="500"
    )
    business_hours: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )

    halted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    halted_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    run_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    runs: Mapped[list[AutomationRun]] = relationship(
        back_populates="automation", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("workspace_id", "name", name="uq_automations_workspace_id_name"),
        Index(
            "ix_automations_trigger_enabled",
            "trigger",
            "is_enabled",
            postgresql_where="is_enabled",
        ),
    )


class AutomationRun(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "automation_runs"

    automation_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("automations.id", ondelete="CASCADE"), nullable=False
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    automation_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True
    )
    contact_external_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status: Mapped[AutomationRunStatus] = mapped_column(
        pg_enum(AutomationRunStatus, "automation_run_status"),
        nullable=False,
        default=AutomationRunStatus.RUNNING,
    )
    was_dry_run: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    trigger_payload: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    node_trace: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    halt_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)

    automation: Mapped[Automation] = relationship(back_populates="runs")

    __table_args__ = (
        Index("ix_automation_runs_automation_id_created_at", "automation_id", "created_at"),
        Index("ix_automation_runs_workspace_id_status", "workspace_id", "status"),
        Index(
            "ix_automation_runs_contact_external_id_created_at",
            "contact_external_id",
            "created_at",
            postgresql_where="contact_external_id IS NOT NULL",
        ),
    )


class Schedule(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "schedules"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    kind: Mapped[ScheduleKind] = mapped_column(pg_enum(ScheduleKind, "schedule_kind"), nullable=False)
    cron_expression: Mapped[str] = mapped_column(String(120), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    failure_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    __table_args__ = (
        UniqueConstraint("workspace_id", "name", name="uq_schedules_workspace_id_name"),
        Index(
            "ix_schedules_next_run_at",
            "next_run_at",
            postgresql_where="is_enabled",
        ),
    )


class AutomationCooldown(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "automation_cooldowns"

    automation_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("automations.id", ondelete="CASCADE"), nullable=False
    )
    platform: Mapped[Platform] = mapped_column(pg_enum(Platform, "platform"), nullable=False)
    contact_external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    last_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    runs_today: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    day: Mapped[str] = mapped_column(String(10), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "automation_id",
            "contact_external_id",
            name="uq_automation_cooldowns_automation_id_contact_external_id",
        ),
    )
