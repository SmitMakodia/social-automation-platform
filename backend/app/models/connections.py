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
from app.models.enums import AccountHealth, Platform, pg_enum


class SocialAccount(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "social_accounts"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    platform: Mapped[Platform] = mapped_column(pg_enum(Platform, "platform"), nullable=False)
    external_id: Mapped[str] = mapped_column(String(160), nullable=False)
    handle: Mapped[str] = mapped_column(String(160), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    avatar_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    profile_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    granted_scopes: Mapped[list[str]] = mapped_column(
        ARRAY(String(120)), nullable=False, default=list, server_default="{}"
    )
    missing_scopes: Mapped[list[str]] = mapped_column(
        ARRAY(String(120)), nullable=False, default=list, server_default="{}"
    )
    health: Mapped[AccountHealth] = mapped_column(
        pg_enum(AccountHealth, "account_health"),
        nullable=False,
        default=AccountHealth.HEALTHY,
        server_default=AccountHealth.HEALTHY.value,
    )
    health_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_mock: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    connected_by_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    last_validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_metrics_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_inbox_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    inbox_cursor: Mapped[str | None] = mapped_column(String(400), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")

    token: Mapped[OAuthToken | None] = relationship(
        back_populates="account", cascade="all, delete-orphan", uselist=False
    )
    targets: Mapped[list[PlatformTarget]] = relationship(
        back_populates="account", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "platform",
            "external_id",
            name="uq_social_accounts_workspace_id_platform_external_id",
        ),
        Index("ix_social_accounts_workspace_id_platform", "workspace_id", "platform"),
        Index(
            "ix_social_accounts_health_enabled",
            "health",
            "is_enabled",
            postgresql_where="is_enabled",
        ),
    )


class OAuthToken(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "oauth_tokens"

    social_account_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("social_accounts.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    access_token_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    refresh_token_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    token_type: Mapped[str] = mapped_column(String(40), nullable=False, default="bearer")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    refresh_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_refreshed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    refresh_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    key_fingerprint: Mapped[str] = mapped_column(String(16), nullable=False)

    account: Mapped[SocialAccount] = relationship(back_populates="token")

    __table_args__ = (
        Index(
            "ix_oauth_tokens_expires_at",
            "expires_at",
            postgresql_where="expires_at IS NOT NULL",
        ),
    )


class PlatformTarget(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "platform_targets"

    social_account_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("social_accounts.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    name: Mapped[str] = mapped_column(String(240), nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")

    account: Mapped[SocialAccount] = relationship(back_populates="targets")

    __table_args__ = (
        UniqueConstraint(
            "social_account_id",
            "kind",
            "external_id",
            name="uq_platform_targets_social_account_id_kind_external_id",
        ),
    )


class GoogleConnection(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "google_connections"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    access_token_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    refresh_token_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    granted_scopes: Mapped[list[str]] = mapped_column(
        ARRAY(String(160)), nullable=False, default=list, server_default="{}"
    )
    key_fingerprint: Mapped[str] = mapped_column(String(16), nullable=False)
    connected_by_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
