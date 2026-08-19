from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    ARRAY,
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import MediaKind, MediaSource, pg_enum


class MediaFolder(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "media_folders"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("media_folders.id", ondelete="CASCADE"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "workspace_id", "parent_id", "name", name="uq_media_folders_workspace_id_parent_id_name"
        ),
    )


class MediaAsset(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "media_assets"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    folder_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("media_folders.id", ondelete="SET NULL"), nullable=True
    )
    source: Mapped[MediaSource] = mapped_column(pg_enum(MediaSource, "media_source"), nullable=False)
    kind: Mapped[MediaKind] = mapped_column(pg_enum(MediaKind, "media_kind"), nullable=False)
    filename: Mapped[str] = mapped_column(String(320), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(400), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    aspect_ratio: Mapped[float | None] = mapped_column(Numeric(8, 4), nullable=True)
    video_codec: Mapped[str | None] = mapped_column(String(40), nullable=True)
    audio_codec: Mapped[str | None] = mapped_column(String(40), nullable=True)
    frame_rate: Mapped[float | None] = mapped_column(Numeric(6, 2), nullable=True)
    alt_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    tags: Mapped[list[str]] = mapped_column(
        ARRAY(String(60)), nullable=False, default=list, server_default="{}"
    )
    drive_file_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    public_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    public_url_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    usage_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    probe_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")

    __table_args__ = (
        UniqueConstraint(
            "workspace_id", "checksum_sha256", name="uq_media_assets_workspace_id_checksum_sha256"
        ),
        Index(
            "ix_media_assets_workspace_id_created_at",
            "workspace_id",
            "created_at",
            postgresql_where="deleted_at IS NULL",
        ),
        Index("ix_media_assets_workspace_id_kind", "workspace_id", "kind"),
        Index("ix_media_assets_drive_file_id", "drive_file_id", postgresql_where="drive_file_id IS NOT NULL"),
    )


class PostMedia(Base, TimestampMixin):
    __tablename__ = "post_media"

    post_target_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("post_targets.id", ondelete="CASCADE"),
        primary_key=True,
    )
    media_asset_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("media_assets.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    asset: Mapped[MediaAsset] = relationship()

    __table_args__ = (
        Index("ix_post_media_post_target_id_position", "post_target_id", "position"),
    )
