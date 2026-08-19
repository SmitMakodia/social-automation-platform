from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import DbSession, Workspace_
from app.core.rbac import Permission
from app.db.pagination import apply_keyset, build_page, clamp_limit
from app.models.connections import SocialAccount
from app.models.conversations import CannedReply, Conversation
from app.models.enums import (
    ConversationKind,
    ConversationStatus,
    Platform,
    SentBy,
    Sentiment,
)
from app.platforms.capabilities import manifest_for
from app.schemas.common import OkResponse, PageResponse
from app.services import inbox as inbox_service

router = APIRouter(prefix="/inbox", tags=["inbox"])


class ReplyRequest(BaseModel):
    body: str = Field(min_length=1, max_length=8000)
    mode: str = Field(default="reply")


class UpdateConversationRequest(BaseModel):
    status: ConversationStatus | None = None
    assigned_to_id: uuid.UUID | None = None
    sentiment: Sentiment | None = None
    tags: list[str] | None = None
    snoozed_until: datetime | None = None


class ModerateRequest(BaseModel):
    action: str = Field(pattern="^(hide|unhide|delete|like)$")


class CannedReplyRequest(BaseModel):
    shortcut: str = Field(min_length=1, max_length=60)
    title: str = Field(min_length=1, max_length=160)
    body: str = Field(min_length=1, max_length=4000)


def _conversation_out(conversation: Conversation, include_messages: bool = False) -> dict[str, Any]:
    manifest = manifest_for(conversation.platform)
    payload: dict[str, Any] = {
        "id": str(conversation.id),
        "platform": conversation.platform.value,
        "label": manifest.label,
        "color_slot": manifest.color_slot,
        "kind": conversation.kind.value,
        "status": conversation.status.value,
        "sentiment": conversation.sentiment.value,
        "intent": conversation.intent,
        "tags": list(conversation.tags or []),
        "participant_handle": conversation.participant_handle,
        "participant_name": conversation.participant_name,
        "participant_avatar_url": conversation.participant_avatar_url,
        "assigned_to_id": str(conversation.assigned_to_id) if conversation.assigned_to_id else None,
        "unread_count": conversation.unread_count,
        "automated_message_count": conversation.automated_message_count,
        "private_reply_sent": conversation.private_reply_sent,
        "last_message_at": (
            conversation.last_message_at.isoformat() if conversation.last_message_at else None
        ),
        "first_response_seconds": conversation.first_response_seconds,
        "window_expires_at": (
            conversation.window_expires_at.isoformat() if conversation.window_expires_at else None
        ),
        "window_open": inbox_service.window_is_open(conversation),
        "window_remaining_seconds": inbox_service.window_remaining_seconds(conversation),
        "window_hours": manifest.conversations.dm_window_hours,
        "human_only_outside_window": manifest.conversations.human_only_outside_window,
        "can_private_reply": (
            manifest.conversations.private_reply and not conversation.private_reply_sent
        ),
        "can_dm": manifest.conversations.dm,
        "can_hide": manifest.conversations.can_hide_comments,
        "can_delete": manifest.conversations.can_delete_comments,
        "can_like": manifest.conversations.can_like_comments,
        "post_target_id": (
            str(conversation.post_target_id) if conversation.post_target_id else None
        ),
        "created_at": conversation.created_at.isoformat(),
    }
    if include_messages:
        payload["messages"] = [
            {
                "id": str(message.id),
                "direction": message.direction.value,
                "sent_by": message.sent_by.value,
                "body": message.body,
                "media_urls": list(message.media_urls or []),
                "sent_at": message.sent_at.isoformat(),
                "is_draft": message.is_draft,
                "draft_reason": message.draft_reason,
                "delivery_status": message.delivery_status,
            }
            for message in sorted(conversation.messages, key=lambda m: m.sent_at)
        ]
    return payload


@router.get("", response_model=PageResponse[dict])
async def list_conversations(
    session: DbSession,
    context: Workspace_,
    cursor: str | None = None,
    limit: int = 25,
    conversation_status: ConversationStatus | None = Query(default=None, alias="status"),
    platform: Platform | None = None,
    kind: ConversationKind | None = None,
    assigned_to_id: uuid.UUID | None = None,
    unread_only: bool = False,
    window_open_only: bool = False,
) -> PageResponse[dict]:
    context.require(Permission.INBOX_READ)
    bounded = clamp_limit(limit)

    statement = select(Conversation).where(Conversation.workspace_id == context.workspace_id)
    if conversation_status is not None:
        statement = statement.where(Conversation.status == conversation_status)
    if platform is not None:
        statement = statement.where(Conversation.platform == platform)
    if kind is not None:
        statement = statement.where(Conversation.kind == kind)
    if assigned_to_id is not None:
        statement = statement.where(Conversation.assigned_to_id == assigned_to_id)
    if unread_only:
        statement = statement.where(Conversation.unread_count > 0)

    statement = apply_keyset(
        statement, Conversation.created_at, Conversation.id, cursor, bounded
    )
    rows = list((await session.scalars(statement)).all())
    if window_open_only:
        rows = [row for row in rows if inbox_service.window_is_open(row)]

    page = build_page(rows, bounded)
    return PageResponse[dict](
        items=[_conversation_out(row) for row in page.items],
        next_cursor=page.next_cursor,
        has_more=page.has_more,
    )


@router.post("/sync", response_model=dict)
async def sync_now(session: DbSession, context: Workspace_) -> dict[str, int]:
    context.require(Permission.INBOX_READ)
    accounts = (
        await session.scalars(
            select(SocialAccount).where(
                SocialAccount.workspace_id == context.workspace_id,
                SocialAccount.is_enabled.is_(True),
            )
        )
    ).all()

    threads = 0
    messages = 0
    for account in accounts:
        result = await inbox_service.sync_account(session, account)
        threads += result["threads"]
        messages += result["messages"]
    await session.commit()
    return {"threads": threads, "messages": messages}


@router.get("/canned-replies", response_model=list[dict])
async def list_canned(session: DbSession, context: Workspace_) -> list[dict[str, Any]]:
    context.require(Permission.INBOX_READ)
    rows = (
        await session.scalars(
            select(CannedReply)
            .where(CannedReply.workspace_id == context.workspace_id)
            .order_by(CannedReply.usage_count.desc())
        )
    ).all()
    return [
        {
            "id": str(row.id),
            "shortcut": row.shortcut,
            "title": row.title,
            "body": row.body,
            "usage_count": row.usage_count,
        }
        for row in rows
    ]


@router.post("/canned-replies", response_model=dict)
async def create_canned(
    payload: CannedReplyRequest, session: DbSession, context: Workspace_
) -> dict[str, Any]:
    context.require(Permission.INBOX_MODERATE)
    reply = CannedReply(
        workspace_id=context.workspace_id,
        shortcut=payload.shortcut,
        title=payload.title,
        body=payload.body,
    )
    session.add(reply)
    await session.commit()
    return {"id": str(reply.id), "shortcut": reply.shortcut, "title": reply.title}


@router.get("/{conversation_id}", response_model=dict)
async def read_conversation(
    conversation_id: uuid.UUID, session: DbSession, context: Workspace_
) -> dict[str, Any]:
    context.require(Permission.INBOX_READ)
    conversation = await inbox_service.load_conversation(
        session, workspace_id=context.workspace_id, conversation_id=conversation_id
    )
    conversation.unread_count = 0
    await session.commit()
    return _conversation_out(conversation, include_messages=True)


@router.post("/{conversation_id}/reply", response_model=dict)
async def reply(
    conversation_id: uuid.UUID,
    payload: ReplyRequest,
    session: DbSession,
    context: Workspace_,
) -> dict[str, Any]:
    context.require(Permission.INBOX_REPLY)
    conversation = await inbox_service.load_conversation(
        session, workspace_id=context.workspace_id, conversation_id=conversation_id
    )
    message = await inbox_service.send_reply(
        session,
        conversation=conversation,
        body=payload.body,
        mode=payload.mode,
        author_id=context.user.id,
        sent_by=SentBy.HUMAN,
    )
    await session.commit()
    return {
        "id": str(message.id),
        "body": message.body,
        "sent_at": message.sent_at.isoformat(),
        "mode": payload.mode,
    }


@router.patch("/{conversation_id}", response_model=dict)
async def update_conversation(
    conversation_id: uuid.UUID,
    payload: UpdateConversationRequest,
    session: DbSession,
    context: Workspace_,
) -> dict[str, Any]:
    context.require(Permission.INBOX_REPLY)
    conversation = await inbox_service.load_conversation(
        session, workspace_id=context.workspace_id, conversation_id=conversation_id
    )
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(conversation, field, value)
    await session.commit()
    return _conversation_out(conversation)


@router.post("/{conversation_id}/moderate", response_model=OkResponse)
async def moderate(
    conversation_id: uuid.UUID,
    payload: ModerateRequest,
    session: DbSession,
    context: Workspace_,
) -> OkResponse:
    context.require(Permission.INBOX_MODERATE)
    conversation = await inbox_service.load_conversation(
        session, workspace_id=context.workspace_id, conversation_id=conversation_id
    )
    await inbox_service.moderate(session, conversation=conversation, action=payload.action)
    await session.commit()
    return OkResponse()


@router.post("/{conversation_id}/ai-draft", response_model=dict)
async def ai_draft(
    conversation_id: uuid.UUID, session: DbSession, context: Workspace_
) -> dict[str, Any]:
    context.require(Permission.AI_USE)
    from app.services import ai as ai_service

    conversation = await inbox_service.load_conversation(
        session, workspace_id=context.workspace_id, conversation_id=conversation_id
    )
    last_inbound = next(
        (
            message
            for message in sorted(
                conversation.messages, key=lambda m: m.sent_at, reverse=True
            )
            if message.direction.value == "inbound"
        ),
        None,
    )
    draft = await ai_service.draft_reply(
        session,
        workspace_id=context.workspace_id,
        incoming=last_inbound.body if last_inbound else "",
        brand_voice=context.workspace.brand_voice,
        user_id=context.user.id,
    )
    await session.commit()
    return {"draft": draft, "enabled": ai_service.enabled()}
