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
    ConversationKind,
    ConversationStatus,
    MessageDirection,
    Platform,
    SentBy,
    Sentiment,
    pg_enum,
)


class Conversation(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "conversations"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    social_account_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("social_accounts.id", ondelete="CASCADE"), nullable=False
    )
    platform: Mapped[Platform] = mapped_column(pg_enum(Platform, "platform"), nullable=False)
    kind: Mapped[ConversationKind] = mapped_column(
        pg_enum(ConversationKind, "conversation_kind"), nullable=False
    )
    external_thread_id: Mapped[str] = mapped_column(String(200), nullable=False)
    post_target_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("post_targets.id", ondelete="SET NULL"), nullable=True
    )
    participant_external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    participant_handle: Mapped[str | None] = mapped_column(String(200), nullable=True)
    participant_name: Mapped[str | None] = mapped_column(String(240), nullable=True)
    participant_avatar_url: Mapped[str | None] = mapped_column(Text, nullable=True)

    status: Mapped[ConversationStatus] = mapped_column(
        pg_enum(ConversationStatus, "conversation_status"),
        nullable=False,
        default=ConversationStatus.OPEN,
        server_default=ConversationStatus.OPEN.value,
    )
    sentiment: Mapped[Sentiment] = mapped_column(
        pg_enum(Sentiment, "sentiment"),
        nullable=False,
        default=Sentiment.UNKNOWN,
        server_default=Sentiment.UNKNOWN.value,
    )
    intent: Mapped[str | None] = mapped_column(String(60), nullable=True)
    tags: Mapped[list[str]] = mapped_column(
        ARRAY(String(60)), nullable=False, default=list, server_default="{}"
    )
    assigned_to_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    window_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_inbound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    first_response_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    unread_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    automated_message_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    private_reply_sent: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")

    messages: Mapped[list[Message]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", order_by="Message.sent_at"
    )

    __table_args__ = (
        UniqueConstraint(
            "social_account_id",
            "kind",
            "external_thread_id",
            name="uq_conversations_social_account_id_kind_external_thread_id",
        ),
        Index(
            "ix_conversations_workspace_id_status_last_message_at",
            "workspace_id",
            "status",
            "last_message_at",
        ),
        Index(
            "ix_conversations_assigned_to_id",
            "assigned_to_id",
            postgresql_where="assigned_to_id IS NOT NULL",
        ),
        Index(
            "ix_conversations_window_expires_at",
            "window_expires_at",
            postgresql_where="window_expires_at IS NOT NULL",
        ),
        Index(
            "ix_conversations_post_target_id",
            "post_target_id",
            postgresql_where="post_target_id IS NOT NULL",
        ),
    )


class Message(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "messages"

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    direction: Mapped[MessageDirection] = mapped_column(
        pg_enum(MessageDirection, "message_direction"), nullable=False
    )
    sent_by: Mapped[SentBy] = mapped_column(pg_enum(SentBy, "sent_by"), nullable=False)
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    automation_run_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("automation_runs.id", ondelete="SET NULL"), nullable=True
    )
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    media_urls: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, default=list, server_default="{}"
    )
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    delivery_status: Mapped[str] = mapped_column(String(40), nullable=False, default="delivered")
    is_draft: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    draft_reason: Mapped[str | None] = mapped_column(String(160), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")

    conversation: Mapped[Conversation] = relationship(back_populates="messages")

    __table_args__ = (
        UniqueConstraint(
            "conversation_id", "external_id", name="uq_messages_conversation_id_external_id"
        ),
        Index("ix_messages_conversation_id_sent_at", "conversation_id", "sent_at"),
        Index("ix_messages_workspace_id_sent_by_sent_at", "workspace_id", "sent_by", "sent_at"),
    )


class PrivateReplyLedger(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "private_reply_ledger"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    platform: Mapped[Platform] = mapped_column(pg_enum(Platform, "platform"), nullable=False)
    comment_external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True
    )
    succeeded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    __table_args__ = (
        UniqueConstraint(
            "platform",
            "comment_external_id",
            name="uq_private_reply_ledger_platform_comment_external_id",
        ),
    )


class CannedReply(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "canned_replies"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    shortcut: Mapped[str] = mapped_column(String(60), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    usage_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    __table_args__ = (
        UniqueConstraint("workspace_id", "shortcut", name="uq_canned_replies_workspace_id_shortcut"),
    )
