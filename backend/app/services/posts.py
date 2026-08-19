from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.attributes import set_committed_value

from app.core.errors import ConflictError, NotFoundError, StaleVersionError, ValidationError
from app.core.log import get_logger
from app.models.connections import SocialAccount
from app.models.content import Approval, Post, PostTarget, PostVersion
from app.models.enums import (
    AccountHealth,
    ApprovalAction,
    PostStatus,
    TargetStatus,
)
from app.models.media import MediaAsset, PostMedia
from app.platforms.capabilities import blocking, manifest_for
from app.platforms.capabilities import validate as validate_capability
from app.services import media as media_service

logger = get_logger("posts")

EDITABLE_STATUSES = {
    PostStatus.DRAFT,
    PostStatus.IN_REVIEW,
    PostStatus.CHANGES_REQUESTED,
    PostStatus.APPROVED,
    PostStatus.SCHEDULED,
}

CANCELLABLE_TARGETS = {TargetStatus.DRAFT, TargetStatus.SCHEDULED, TargetStatus.DEFERRED}

TRANSITIONS: dict[PostStatus, set[PostStatus]] = {
    PostStatus.DRAFT: {PostStatus.IN_REVIEW, PostStatus.APPROVED, PostStatus.CANCELLED},
    PostStatus.IN_REVIEW: {
        PostStatus.APPROVED,
        PostStatus.CHANGES_REQUESTED,
        PostStatus.DRAFT,
        PostStatus.CANCELLED,
    },
    PostStatus.CHANGES_REQUESTED: {PostStatus.IN_REVIEW, PostStatus.DRAFT, PostStatus.CANCELLED},
    PostStatus.APPROVED: {PostStatus.SCHEDULED, PostStatus.DRAFT, PostStatus.CANCELLED},
    PostStatus.SCHEDULED: {
        PostStatus.PUBLISHING,
        PostStatus.APPROVED,
        PostStatus.DRAFT,
        PostStatus.CANCELLED,
    },
    PostStatus.PUBLISHING: {
        PostStatus.PUBLISHED,
        PostStatus.PARTIALLY_FAILED,
        PostStatus.FAILED,
    },
    PostStatus.PUBLISHED: set(),
    PostStatus.PARTIALLY_FAILED: {PostStatus.PUBLISHED, PostStatus.FAILED},
    PostStatus.FAILED: {PostStatus.SCHEDULED, PostStatus.DRAFT, PostStatus.CANCELLED},
    PostStatus.CANCELLED: {PostStatus.DRAFT},
}


def validate_timezone(name: str) -> str:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValidationError(f"Unknown timezone: {name}", details={"field": "timezone"}) from exc
    return name


def assert_transition(current: PostStatus, target: PostStatus) -> None:
    if target == current:
        return
    if target not in TRANSITIONS[current]:
        raise ConflictError(
            f"A post cannot move from {current.value} to {target.value}",
            details={"from": current.value, "to": target.value},
        )


async def load_post(
    session: AsyncSession, *, workspace_id: uuid.UUID, post_id: uuid.UUID
) -> Post:
    post = await session.scalar(
        select(Post)
        .where(
            Post.id == post_id,
            Post.workspace_id == workspace_id,
            Post.deleted_at.is_(None),
        )
        .options(
            selectinload(Post.targets).selectinload(PostTarget.media_links).selectinload(
                PostMedia.asset
            ),
            selectinload(Post.approvals),
        )
    )
    if post is None:
        raise NotFoundError("Post not found")
    return post


async def bump_version(session: AsyncSession, post: Post, expected: int) -> int:
    result = await session.execute(
        update(Post)
        .where(Post.id == post.id, Post.version == expected)
        .values(version=expected + 1, updated_at=datetime.now(UTC))
        .returning(Post.version)
    )
    new_version = result.scalar_one_or_none()
    if new_version is None:
        raise StaleVersionError(
            "This post was changed by someone else. Reload before saving again.",
            details={"expected_version": expected, "actual_version": post.version},
        )
    post.version = new_version
    return new_version


async def snapshot_version(session: AsyncSession, post: Post, author_id: uuid.UUID | None) -> None:
    session.add(
        PostVersion(
            post_id=post.id,
            version=post.version,
            author_id=author_id,
            summary=(post.master_body or "")[:240],
            snapshot={
                "title": post.title,
                "master_body": post.master_body,
                "status": post.status.value,
                "scheduled_at": post.scheduled_at.isoformat() if post.scheduled_at else None,
                "targets": [
                    {
                        "platform": target.platform.value,
                        "social_account_id": str(target.social_account_id),
                        "body": target.body,
                        "variant": target.variant,
                        "platform_options": target.platform_options,
                        "media_ids": [str(link.media_asset_id) for link in target.media_links],
                    }
                    for target in post.targets
                ],
            },
        )
    )


async def _resolve_accounts(
    session: AsyncSession, workspace_id: uuid.UUID, account_ids: list[uuid.UUID]
) -> dict[uuid.UUID, SocialAccount]:
    if not account_ids:
        return {}
    rows = (
        await session.scalars(
            select(SocialAccount).where(
                SocialAccount.workspace_id == workspace_id,
                SocialAccount.id.in_(account_ids),
            )
        )
    ).all()
    found = {row.id: row for row in rows}
    missing = set(account_ids) - set(found)
    if missing:
        raise ValidationError(
            "One or more selected accounts are not in this workspace",
            details={"missing": [str(m) for m in missing]},
        )
    disabled = [row.handle for row in rows if not row.is_enabled]
    if disabled:
        raise ValidationError(
            f"These accounts are disconnected: {', '.join(disabled)}",
            details={"accounts": disabled},
        )
    return found


async def _attach_media(
    session: AsyncSession,
    target: PostTarget,
    workspace_id: uuid.UUID,
    media_ids: list[uuid.UUID],
) -> list[MediaAsset]:
    existing = list(
        (
            await session.scalars(
                select(PostMedia).where(PostMedia.post_target_id == target.id)
            )
        ).all()
    )
    set_committed_value(target, "media_links", existing)

    for link in existing:
        await session.delete(link)
    await session.flush()
    set_committed_value(target, "media_links", [])

    if not media_ids:
        return []

    rows = (
        await session.scalars(
            select(MediaAsset).where(
                MediaAsset.workspace_id == workspace_id,
                MediaAsset.id.in_(media_ids),
                MediaAsset.deleted_at.is_(None),
            )
        )
    ).all()
    by_id = {row.id: row for row in rows}
    missing = set(media_ids) - set(by_id)
    if missing:
        raise ValidationError(
            "One or more media assets were not found",
            details={"missing": [str(m) for m in missing]},
        )

    links: list[PostMedia] = []
    ordered: list[MediaAsset] = []
    for position, asset_id in enumerate(media_ids):
        asset = by_id[asset_id]
        link = PostMedia(
            post_target_id=target.id, media_asset_id=asset.id, position=position
        )
        link.asset = asset
        session.add(link)
        links.append(link)
        await media_service.ensure_public_url(session, asset)
        ordered.append(asset)

    target.media_links = links
    await session.flush()
    return ordered


async def run_preflight(
    session: AsyncSession, post: Post, targets: list[PostTarget] | None = None
) -> dict[str, list[dict[str, Any]]]:
    report: dict[str, list[dict[str, Any]]] = {}
    for target in targets or post.targets:
        assets = [link.asset for link in sorted(target.media_links, key=lambda x: x.position)]
        candidates = [media_service.to_candidate(asset) for asset in assets]
        issues = validate_capability(
            target.platform,
            body=target.body,
            media=candidates,
            options=target.platform_options or {},
            title=post.title,
            publish_target_id=(
                str(target.platform_target_id) if target.platform_target_id else None
            ),
        )
        payload = [issue.as_dict() for issue in issues]
        target.preflight_json = {
            "checked_at": datetime.now(UTC).isoformat(),
            "issues": payload,
            "blocking": len(blocking(issues)),
        }
        report[str(target.id)] = payload
    return report


async def create_post(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    author_id: uuid.UUID,
    title: str,
    master_body: str,
    timezone: str,
    campaign_id: uuid.UUID | None,
    scheduled_at: datetime | None,
    targets: list[dict[str, Any]],
    tags: list[str] | None = None,
) -> Post:
    validate_timezone(timezone)
    account_ids = [uuid.UUID(str(item["social_account_id"])) for item in targets]
    accounts = await _resolve_accounts(session, workspace_id, account_ids)

    post = Post(
        workspace_id=workspace_id,
        campaign_id=campaign_id,
        title=title[:240],
        master_body=master_body,
        timezone=timezone,
        scheduled_at=scheduled_at,
        created_by_id=author_id,
        tags=tags or [],
        status=PostStatus.DRAFT,
    )
    session.add(post)
    await session.flush()
    set_committed_value(post, "targets", [])
    set_committed_value(post, "approvals", [])

    for item in targets:
        account = accounts[uuid.UUID(str(item["social_account_id"]))]
        manifest = manifest_for(account.platform)
        body = item.get("body")
        target = PostTarget(
            post_id=post.id,
            workspace_id=workspace_id,
            social_account_id=account.id,
            platform=account.platform,
            platform_target_id=item.get("platform_target_id"),
            body=body if body is not None else master_body,
            body_is_overridden=body is not None and body != master_body,
            variant=manifest.variant_or_default(item.get("variant")),
            platform_options=item.get("platform_options") or {},
            idempotency_key=uuid.uuid4(),
            scheduled_at=scheduled_at,
            status=TargetStatus.DRAFT,
        )
        session.add(target)
        await session.flush()
        set_committed_value(target, "media_links", [])
        await _attach_media(
            session,
            target,
            workspace_id,
            [uuid.UUID(str(m)) for m in (item.get("media_ids") or [])],
        )
        post.targets.append(target)

    await session.flush()
    await run_preflight(session, post)
    await snapshot_version(session, post, author_id)
    return post


async def update_post(
    session: AsyncSession,
    *,
    post: Post,
    expected_version: int,
    author_id: uuid.UUID,
    changes: dict[str, Any],
    targets: list[dict[str, Any]] | None = None,
) -> Post:
    if post.status not in EDITABLE_STATUSES:
        raise ConflictError(
            f"A {post.status.value} post cannot be edited",
            details={"status": post.status.value},
        )

    await bump_version(session, post, expected_version)

    if "timezone" in changes and changes["timezone"]:
        validate_timezone(changes["timezone"])

    for field in ("title", "master_body", "timezone", "campaign_id", "scheduled_at", "tags"):
        if field in changes:
            setattr(post, field, changes[field])

    if "scheduled_at" in changes:
        for target in post.targets:
            if target.status in CANCELLABLE_TARGETS:
                target.scheduled_at = changes["scheduled_at"]

    if targets is not None:
        await _replace_targets(session, post, targets)

    if post.status in {PostStatus.APPROVED, PostStatus.SCHEDULED} and (
        "master_body" in changes or targets is not None
    ):
        post.status = PostStatus.DRAFT
        post.approved_by_id = None
        post.approved_at = None
        for target in post.targets:
            if target.status is TargetStatus.SCHEDULED:
                target.status = TargetStatus.DRAFT

    await session.flush()
    await run_preflight(session, post)
    await snapshot_version(session, post, author_id)
    return post


async def _replace_targets(
    session: AsyncSession, post: Post, incoming: list[dict[str, Any]]
) -> None:
    workspace_id = post.workspace_id
    account_ids = [uuid.UUID(str(item["social_account_id"])) for item in incoming]
    accounts = await _resolve_accounts(session, workspace_id, account_ids)

    by_account = {target.social_account_id: target for target in post.targets}
    keep: set[uuid.UUID] = set()

    for item in incoming:
        account = accounts[uuid.UUID(str(item["social_account_id"]))]
        manifest = manifest_for(account.platform)
        target = by_account.get(account.id)

        if target is not None and target.status not in CANCELLABLE_TARGETS:
            keep.add(account.id)
            continue

        if target is None:
            target = PostTarget(
                post_id=post.id,
                workspace_id=workspace_id,
                social_account_id=account.id,
                platform=account.platform,
                idempotency_key=uuid.uuid4(),
                status=TargetStatus.DRAFT,
            )
            session.add(target)
            await session.flush()
            set_committed_value(target, "media_links", [])
            post.targets.append(target)

        body = item.get("body")
        target.body = body if body is not None else post.master_body
        target.body_is_overridden = body is not None and body != post.master_body
        target.variant = manifest.variant_or_default(item.get("variant"))
        target.platform_options = item.get("platform_options") or {}
        target.platform_target_id = item.get("platform_target_id")
        target.scheduled_at = post.scheduled_at
        await _attach_media(
            session,
            target,
            workspace_id,
            [uuid.UUID(str(m)) for m in (item.get("media_ids") or [])],
        )
        keep.add(account.id)

    for target in list(post.targets):
        if target.social_account_id not in keep and target.status in CANCELLABLE_TARGETS:
            post.targets.remove(target)
            await session.delete(target)

    await session.flush()


async def submit_for_review(
    session: AsyncSession, *, post: Post, actor_id: uuid.UUID, comment: str | None = None
) -> Post:
    assert_transition(post.status, PostStatus.IN_REVIEW)
    report = await run_preflight(session, post)
    blocked = {
        target_id: [i for i in issues if i["severity"] == "error"]
        for target_id, issues in report.items()
    }
    if any(blocked.values()):
        raise ValidationError(
            "Fix the blocking issues before submitting for review",
            details={"preflight": blocked},
        )

    post.status = PostStatus.IN_REVIEW
    session.add(
        Approval(
            post_id=post.id,
            actor_id=actor_id,
            action=ApprovalAction.SUBMITTED,
            comment=comment,
            post_version=post.version,
        )
    )
    return post


async def decide(
    session: AsyncSession,
    *,
    post: Post,
    actor_id: uuid.UUID,
    action: ApprovalAction,
    comment: str | None = None,
) -> Post:
    if action is ApprovalAction.APPROVED:
        assert_transition(post.status, PostStatus.APPROVED)
        post.status = PostStatus.APPROVED
        post.approved_by_id = actor_id
        post.approved_at = datetime.now(UTC)
    elif action is ApprovalAction.CHANGES_REQUESTED:
        assert_transition(post.status, PostStatus.CHANGES_REQUESTED)
        post.status = PostStatus.CHANGES_REQUESTED
    elif action is ApprovalAction.REJECTED:
        assert_transition(post.status, PostStatus.CANCELLED)
        post.status = PostStatus.CANCELLED
        for target in post.targets:
            if target.status in CANCELLABLE_TARGETS:
                target.status = TargetStatus.CANCELLED

    session.add(
        Approval(
            post_id=post.id,
            actor_id=actor_id,
            action=action,
            comment=comment,
            post_version=post.version,
        )
    )
    return post


async def schedule(
    session: AsyncSession,
    *,
    post: Post,
    when: datetime | None,
    require_approval: bool,
    actor_id: uuid.UUID,
) -> Post:
    if require_approval and post.status is not PostStatus.APPROVED:
        raise ConflictError(
            "This workspace requires approval before scheduling",
            details={"status": post.status.value},
        )
    if not require_approval and post.status in {PostStatus.DRAFT, PostStatus.CHANGES_REQUESTED}:
        post.status = PostStatus.APPROVED
        post.approved_by_id = actor_id
        post.approved_at = datetime.now(UTC)

    assert_transition(post.status, PostStatus.SCHEDULED)

    report = await run_preflight(session, post)
    blocked = {k: [i for i in v if i["severity"] == "error"] for k, v in report.items()}
    if any(blocked.values()):
        raise ValidationError(
            "Fix the blocking issues before scheduling", details={"preflight": blocked}
        )

    if not post.targets:
        raise ValidationError("Add at least one platform before scheduling")

    degraded = [
        target.platform.value
        for target in post.targets
        if (await session.get(SocialAccount, target.social_account_id)).health
        in {AccountHealth.NEEDS_RECONNECT, AccountHealth.REVOKED}
    ]
    if degraded:
        raise ValidationError(
            f"Reconnect these accounts before scheduling: {', '.join(degraded)}",
            details={"platforms": degraded},
        )

    moment = when or post.scheduled_at
    if moment is None:
        raise ValidationError("Pick a date and time", details={"field": "scheduled_at"})
    if moment <= datetime.now(UTC):
        raise ValidationError(
            "Scheduled time is in the past", details={"field": "scheduled_at"}
        )

    post.scheduled_at = moment
    post.status = PostStatus.SCHEDULED
    for target in post.targets:
        if target.status in CANCELLABLE_TARGETS:
            target.status = TargetStatus.SCHEDULED
            target.scheduled_at = moment
            target.next_attempt_at = None
            target.defer_reason = None
    return post


async def unschedule(session: AsyncSession, *, post: Post) -> Post:
    if post.status is not PostStatus.SCHEDULED:
        raise ConflictError("Only a scheduled post can be moved back to draft")
    post.status = PostStatus.APPROVED
    for target in post.targets:
        if target.status is TargetStatus.SCHEDULED:
            target.status = TargetStatus.DRAFT
    return post


async def cancel(session: AsyncSession, *, post: Post) -> Post:
    assert_transition(post.status, PostStatus.CANCELLED)
    post.status = PostStatus.CANCELLED
    for target in post.targets:
        if target.status in CANCELLABLE_TARGETS:
            target.status = TargetStatus.CANCELLED
    return post


async def duplicate(
    session: AsyncSession, *, post: Post, author_id: uuid.UUID
) -> Post:
    clone = Post(
        workspace_id=post.workspace_id,
        campaign_id=post.campaign_id,
        title=f"{post.title} (copy)"[:240],
        master_body=post.master_body,
        timezone=post.timezone,
        tags=list(post.tags or []),
        created_by_id=author_id,
        status=PostStatus.DRAFT,
    )
    session.add(clone)
    await session.flush()
    set_committed_value(clone, "targets", [])
    set_committed_value(clone, "approvals", [])

    for source in post.targets:
        target = PostTarget(
            post_id=clone.id,
            workspace_id=post.workspace_id,
            social_account_id=source.social_account_id,
            platform=source.platform,
            platform_target_id=source.platform_target_id,
            body=source.body,
            body_is_overridden=source.body_is_overridden,
            variant=source.variant,
            platform_options=dict(source.platform_options or {}),
            idempotency_key=uuid.uuid4(),
            status=TargetStatus.DRAFT,
        )
        session.add(target)
        await session.flush()
        links: list[PostMedia] = []
        for link in sorted(source.media_links, key=lambda x: x.position):
            copy = PostMedia(
                post_target_id=target.id,
                media_asset_id=link.media_asset_id,
                position=link.position,
            )
            copy.asset = link.asset
            session.add(copy)
            links.append(copy)
        set_committed_value(target, "media_links", links)
        clone.targets.append(target)

    await session.flush()
    await run_preflight(session, clone)
    return clone


def rollup_status(post: Post) -> PostStatus:
    statuses = {target.status for target in post.targets}
    if not statuses:
        return post.status
    if statuses <= {TargetStatus.PUBLISHED}:
        return PostStatus.PUBLISHED
    if statuses <= {TargetStatus.FAILED, TargetStatus.CANCELLED}:
        return PostStatus.FAILED
    if TargetStatus.PUBLISHED in statuses and (
        TargetStatus.FAILED in statuses or TargetStatus.CANCELLED in statuses
    ):
        terminal = statuses <= {
            TargetStatus.PUBLISHED,
            TargetStatus.FAILED,
            TargetStatus.CANCELLED,
        }
        return PostStatus.PARTIALLY_FAILED if terminal else PostStatus.PUBLISHING
    if TargetStatus.PUBLISHING in statuses:
        return PostStatus.PUBLISHING
    return post.status
