from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import cache
from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.core.log import get_logger
from app.models.connections import SocialAccount
from app.models.content import PostTarget
from app.models.conversations import (
    Conversation,
    Message,
    PrivateReplyLedger,
)
from app.models.enums import (
    AccountHealth,
    ConversationKind,
    ConversationStatus,
    ErrorClass,
    MessageDirection,
    Platform,
    SentBy,
)
from app.platforms import registry
from app.platforms.base import ConversationThread, InboundMessage, PlatformError
from app.platforms.capabilities import manifest_for
from app.services import tokens as token_service

logger = get_logger("inbox")


class WindowClosedError(ConflictError):
    code = "messaging_window_closed"


def window_is_open(conversation: Conversation) -> bool:
    if conversation.window_expires_at is None:
        return True
    return conversation.window_expires_at > datetime.now(UTC)


def window_remaining_seconds(conversation: Conversation) -> int | None:
    if conversation.window_expires_at is None:
        return None
    return max(0, int((conversation.window_expires_at - datetime.now(UTC)).total_seconds()))


async def sync_account(
    session: AsyncSession, account: SocialAccount, *, max_pages: int = 3
) -> dict[str, int]:
    manifest = manifest_for(account.platform)
    if not (manifest.conversations.comments or manifest.conversations.dm):
        return {"threads": 0, "messages": 0}
    if not account.is_enabled or account.health in {
        AccountHealth.NEEDS_RECONNECT,
        AccountHealth.REVOKED,
    }:
        return {"threads": 0, "messages": 0}

    adapter = registry.adapter_for(account.platform)
    try:
        bundle = await token_service.usable_bundle(session, account)
    except PlatformError:
        return {"threads": 0, "messages": 0}

    cursor = account.inbox_cursor
    threads_seen = 0
    messages_seen = 0

    for _ in range(max_pages):
        try:
            page = await adapter.fetch_conversations(bundle, account.external_id, cursor)
        except PlatformError as exc:
            logger.warning(
                "inbox_sync_failed", platform=account.platform.value, error=exc.message
            )
            break

        for thread in page.threads:
            conversation, created = await upsert_thread(session, account, thread)
            threads_seen += 1
            messages_seen += await append_messages(session, conversation, thread.messages)
            if created:
                await cache.publish(
                    cache.workspace_channel(str(account.workspace_id)),
                    {
                        "event": "inbox.new",
                        "conversation_id": str(conversation.id),
                        "platform": account.platform.value,
                        "kind": conversation.kind.value,
                    },
                )

        cursor = page.next_cursor
        if cursor is None:
            break

    account.inbox_cursor = cursor
    account.last_inbox_sync_at = datetime.now(UTC)
    return {"threads": threads_seen, "messages": messages_seen}


async def upsert_thread(
    session: AsyncSession, account: SocialAccount, thread: ConversationThread
) -> tuple[Conversation, bool]:
    kind = ConversationKind(thread.kind)
    conversation = await session.scalar(
        select(Conversation).where(
            Conversation.social_account_id == account.id,
            Conversation.kind == kind,
            Conversation.external_thread_id == thread.external_thread_id,
        )
    )
    created = conversation is None

    if conversation is None:
        post_target_id = None
        if thread.post_external_id:
            post_target_id = await session.scalar(
                select(PostTarget.id).where(
                    PostTarget.social_account_id == account.id,
                    PostTarget.external_post_id == thread.post_external_id,
                )
            )
        conversation = Conversation(
            workspace_id=account.workspace_id,
            social_account_id=account.id,
            platform=account.platform,
            kind=kind,
            external_thread_id=thread.external_thread_id,
            post_target_id=post_target_id,
            participant_external_id=thread.participant_external_id,
        )
        session.add(conversation)

    conversation.participant_handle = thread.participant_handle
    conversation.participant_name = thread.participant_name
    conversation.window_expires_at = thread.window_expires_at
    conversation.metadata_json = {**(conversation.metadata_json or {}), **thread.raw}
    await session.flush()
    return conversation, created


async def append_messages(
    session: AsyncSession, conversation: Conversation, messages: list[InboundMessage]
) -> int:
    if not messages:
        return 0

    existing = set(
        (
            await session.scalars(
                select(Message.external_id).where(
                    Message.conversation_id == conversation.id,
                    Message.external_id.in_([m.external_id for m in messages]),
                )
            )
        ).all()
    )

    added = 0
    for item in messages:
        if item.external_id in existing:
            continue
        session.add(
            Message(
                conversation_id=conversation.id,
                workspace_id=conversation.workspace_id,
                external_id=item.external_id,
                direction=(
                    MessageDirection.INBOUND if item.from_participant else MessageDirection.OUTBOUND
                ),
                sent_by=SentBy.CONTACT if item.from_participant else SentBy.HUMAN,
                body=item.body,
                media_urls=item.media_urls,
                sent_at=item.sent_at,
                metadata_json=item.raw,
            )
        )
        added += 1

        if item.from_participant:
            conversation.unread_count += 1
            conversation.last_inbound_at = item.sent_at
        if conversation.last_message_at is None or item.sent_at > conversation.last_message_at:
            conversation.last_message_at = item.sent_at

    await session.flush()
    return added


async def load_conversation(
    session: AsyncSession, *, workspace_id: uuid.UUID, conversation_id: uuid.UUID
) -> Conversation:
    conversation = await session.scalar(
        select(Conversation)
        .where(
            Conversation.id == conversation_id,
            Conversation.workspace_id == workspace_id,
        )
        .options(selectinload(Conversation.messages))
    )
    if conversation is None:
        raise NotFoundError("Conversation not found")
    return conversation


async def assert_can_send(
    session: AsyncSession,
    conversation: Conversation,
    *,
    mode: str,
    automated: bool,
) -> None:
    manifest = manifest_for(conversation.platform)

    if mode == "dm" and not manifest.conversations.dm:
        raise ValidationError(f"{manifest.label} has no direct message API")

    if mode == "private_reply":
        if not manifest.conversations.private_reply:
            raise ValidationError(f"{manifest.label} does not support private replies")
        if manifest.conversations.private_reply_once_per_comment:
            already = await session.scalar(
                select(PrivateReplyLedger.id).where(
                    PrivateReplyLedger.platform == conversation.platform,
                    PrivateReplyLedger.comment_external_id == conversation.external_thread_id,
                )
            )
            if already is not None:
                raise ConflictError(
                    f"{manifest.label} allows one private reply per comment, and one was already sent",
                    code="private_reply_already_sent",
                )
        max_age = manifest.conversations.private_reply_max_comment_age_days
        if max_age and conversation.last_inbound_at:
            age = datetime.now(UTC) - conversation.last_inbound_at
            if age > timedelta(days=max_age):
                raise ConflictError(
                    f"{manifest.label} only allows a private reply within {max_age} days "
                    f"of the comment, and this one is {age.days} days old",
                    code="private_reply_too_old",
                )

    if mode in {"dm", "private_reply"} and not window_is_open(conversation):
        if automated and manifest.conversations.human_only_outside_window:
            raise WindowClosedError(
                f"The {manifest.conversations.dm_window_hours} hour messaging window has closed. "
                f"{manifest.label} requires a human to send outside it, so this was saved as a "
                "draft for a person to review and send.",
                details={
                    "window_hours": manifest.conversations.dm_window_hours,
                    "closed_at": (
                        conversation.window_expires_at.isoformat()
                        if conversation.window_expires_at
                        else None
                    ),
                },
            )
        if automated:
            raise WindowClosedError(
                "The messaging window has closed and automated sends are not permitted",
                details={"window_hours": manifest.conversations.dm_window_hours},
            )


async def send_reply(
    session: AsyncSession,
    *,
    conversation: Conversation,
    body: str,
    mode: str = "reply",
    author_id: uuid.UUID | None = None,
    sent_by: SentBy = SentBy.HUMAN,
    automation_run_id: uuid.UUID | None = None,
) -> Message:
    automated = sent_by in {SentBy.AUTOMATION, SentBy.AI}
    await assert_can_send(session, conversation, mode=mode, automated=automated)

    account = await session.get(SocialAccount, conversation.social_account_id)
    if account is None:
        raise NotFoundError("Connected account not found")

    adapter = registry.adapter_for(conversation.platform)
    bundle = await token_service.usable_bundle(session, account)

    thread = ConversationThread(
        kind=conversation.kind.value,
        external_thread_id=conversation.external_thread_id,
        participant_external_id=conversation.participant_external_id,
        participant_handle=conversation.participant_handle,
        participant_name=conversation.participant_name,
        messages=[],
        window_expires_at=conversation.window_expires_at,
    )

    result = await adapter.send_reply(bundle, thread=thread, body=body, mode=mode)

    message = Message(
        conversation_id=conversation.id,
        workspace_id=conversation.workspace_id,
        external_id=result.external_id,
        direction=MessageDirection.OUTBOUND,
        sent_by=sent_by,
        author_id=author_id,
        automation_run_id=automation_run_id,
        body=body,
        sent_at=result.sent_at,
        metadata_json={"mode": mode},
    )
    session.add(message)

    conversation.last_message_at = result.sent_at
    conversation.unread_count = 0
    if automated:
        conversation.automated_message_count += 1
    if conversation.first_response_seconds is None and conversation.last_inbound_at:
        conversation.first_response_seconds = max(
            0, int((result.sent_at - conversation.last_inbound_at).total_seconds())
        )

    if mode == "private_reply":
        conversation.private_reply_sent = True
        session.add(
            PrivateReplyLedger(
                workspace_id=conversation.workspace_id,
                platform=conversation.platform,
                comment_external_id=conversation.external_thread_id,
                conversation_id=conversation.id,
                succeeded=True,
            )
        )

    await session.flush()
    return message


async def save_draft(
    session: AsyncSession,
    *,
    conversation: Conversation,
    body: str,
    reason: str,
    automation_run_id: uuid.UUID | None = None,
) -> Message:
    message = Message(
        conversation_id=conversation.id,
        workspace_id=conversation.workspace_id,
        direction=MessageDirection.OUTBOUND,
        sent_by=SentBy.AI,
        automation_run_id=automation_run_id,
        body=body,
        sent_at=datetime.now(UTC),
        is_draft=True,
        draft_reason=reason[:160],
        delivery_status="draft",
    )
    session.add(message)
    await session.flush()
    return message


async def moderate(
    session: AsyncSession, *, conversation: Conversation, action: str
) -> None:
    manifest = manifest_for(conversation.platform)
    allowed = {
        "hide": manifest.conversations.can_hide_comments,
        "unhide": manifest.conversations.can_hide_comments,
        "delete": manifest.conversations.can_delete_comments,
        "like": manifest.conversations.can_like_comments,
    }
    if not allowed.get(action, False):
        raise ValidationError(
            f"{manifest.label} does not support the {action} action",
            details={"platform": conversation.platform.value, "action": action},
        )

    account = await session.get(SocialAccount, conversation.social_account_id)
    if account is None:
        raise NotFoundError("Connected account not found")

    adapter = registry.adapter_for(conversation.platform)
    bundle = await token_service.usable_bundle(session, account)
    await adapter.moderate(
        bundle, external_comment_id=conversation.external_thread_id, action=action
    )

    if action == "delete":
        conversation.status = ConversationStatus.CLOSED
    conversation.metadata_json = {
        **(conversation.metadata_json or {}),
        "last_moderation": {"action": action, "at": datetime.now(UTC).isoformat()},
    }


def _self_check() -> None:
    from types import SimpleNamespace

    now = datetime.now(UTC)
    open_convo = SimpleNamespace(window_expires_at=now + timedelta(hours=2))
    closed_convo = SimpleNamespace(window_expires_at=now - timedelta(hours=1))
    no_window = SimpleNamespace(window_expires_at=None)

    assert window_is_open(open_convo) is True
    assert window_is_open(closed_convo) is False
    assert window_is_open(no_window) is True

    assert window_remaining_seconds(no_window) is None
    assert 7100 < window_remaining_seconds(open_convo) <= 7200
    assert window_remaining_seconds(closed_convo) == 0

    assert manifest_for(Platform.INSTAGRAM).conversations.human_only_outside_window is True
    assert manifest_for(Platform.THREADS).conversations.dm is False
    assert ErrorClass.VALIDATION_FAILED

    print("inbox self-check passed")


if __name__ == "__main__":
    _self_check()
