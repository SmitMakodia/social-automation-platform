from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.deps import DbSession, Workspace_
from app.core.errors import ConflictError, NotFoundError
from app.core.rbac import Permission
from app.db.pagination import apply_keyset, build_page, clamp_limit
from app.models.content import Post, PostTarget
from app.models.enums import ApprovalAction, Platform, PostStatus, TargetStatus
from app.models.media import PostMedia
from app.platforms.capabilities import estimate_cost, manifest_for
from app.schemas.common import OkResponse, PageResponse
from app.schemas.media import MediaAssetOut
from app.schemas.posts import (
    ApprovalOut,
    CalendarItem,
    CreatePostRequest,
    DecisionRequest,
    PostDetail,
    PostSummary,
    PreflightIssue,
    PreflightResponse,
    RescheduleRequest,
    ScheduleRequest,
    SubmitRequest,
    TargetOut,
    UpdatePostRequest,
)
from app.services import audit
from app.services import posts as post_service
from app.services import publishing as publishing_service

router = APIRouter(prefix="/posts", tags=["posts"])


def _target_out(target: PostTarget) -> TargetOut:
    manifest = manifest_for(target.platform)
    preflight = target.preflight_json or {}
    issues = [PreflightIssue(**issue) for issue in preflight.get("issues", [])]
    return TargetOut(
        id=target.id,
        social_account_id=target.social_account_id,
        platform=target.platform,
        body=target.body,
        body_is_overridden=target.body_is_overridden,
        variant=target.variant,
        platform_target_id=target.platform_target_id,
        platform_options=target.platform_options or {},
        status=target.status,
        scheduled_at=target.scheduled_at,
        published_at=target.published_at,
        external_post_id=target.external_post_id,
        permalink=target.permalink,
        attempt_count=target.attempt_count,
        next_attempt_at=target.next_attempt_at,
        last_error_class=target.last_error_class,
        last_error_message=target.last_error_message,
        defer_reason=target.defer_reason,
        media=[
            MediaAssetOut.model_validate(link.asset)
            for link in sorted(target.media_links, key=lambda x: x.position)
        ],
        issues=issues,
        blocking_count=preflight.get("blocking", 0),
        character_count=len(target.body),
        character_limit=manifest.text.max_chars,
    )


def _detail(post: Post) -> PostDetail:
    return PostDetail(
        **{
            key: getattr(post, key)
            for key in (
                "id",
                "title",
                "master_body",
                "status",
                "timezone",
                "version",
                "campaign_id",
                "scheduled_at",
                "published_at",
                "approved_at",
                "approved_by_id",
                "created_by_id",
                "created_at",
                "updated_at",
            )
        },
        tags=list(post.tags or []),
        targets=[_target_out(target) for target in post.targets],
        approvals=[
            ApprovalOut.model_validate(approval)
            for approval in sorted(post.approvals, key=lambda a: a.created_at)
        ],
    )


@router.get("", response_model=PageResponse[PostSummary])
async def list_posts(
    session: DbSession,
    context: Workspace_,
    cursor: str | None = None,
    limit: int = 25,
    post_status: PostStatus | None = Query(default=None, alias="status"),
    platform: Platform | None = None,
    campaign_id: uuid.UUID | None = None,
    search: str | None = None,
) -> PageResponse[PostSummary]:
    context.require(Permission.POST_READ)
    bounded = clamp_limit(limit)

    statement = (
        select(Post)
        .where(Post.workspace_id == context.workspace_id, Post.deleted_at.is_(None))
        .options(selectinload(Post.targets))
    )
    if post_status is not None:
        statement = statement.where(Post.status == post_status)
    if campaign_id is not None:
        statement = statement.where(Post.campaign_id == campaign_id)
    if search:
        statement = statement.where(Post.master_body.ilike(f"%{search.strip()}%"))
    if platform is not None:
        statement = statement.where(
            Post.id.in_(
                select(PostTarget.post_id).where(PostTarget.platform == platform)
            )
        )

    statement = apply_keyset(statement, Post.created_at, Post.id, cursor, bounded)
    rows = list((await session.scalars(statement)).all())
    page = build_page(rows, bounded)

    return PageResponse[PostSummary](
        items=[
            PostSummary(
                id=post.id,
                title=post.title,
                status=post.status,
                scheduled_at=post.scheduled_at,
                published_at=post.published_at,
                campaign_id=post.campaign_id,
                platforms=sorted({t.platform for t in post.targets}, key=lambda p: p.value),
                target_count=len(post.targets),
                failed_count=sum(1 for t in post.targets if t.status is TargetStatus.FAILED),
                created_at=post.created_at,
            )
            for post in page.items
        ],
        next_cursor=page.next_cursor,
        has_more=page.has_more,
    )


@router.post("", response_model=PostDetail, status_code=status.HTTP_201_CREATED)
async def create_post(
    payload: CreatePostRequest, session: DbSession, context: Workspace_
) -> PostDetail:
    context.require(Permission.POST_WRITE)
    post = await post_service.create_post(
        session,
        workspace_id=context.workspace_id,
        author_id=context.user.id,
        title=payload.title,
        master_body=payload.master_body,
        timezone=payload.timezone or context.workspace.timezone,
        campaign_id=payload.campaign_id,
        scheduled_at=payload.scheduled_at,
        targets=[item.model_dump() for item in payload.targets],
        tags=payload.tags,
    )
    await session.commit()
    return _detail(await post_service.load_post(session, workspace_id=context.workspace_id, post_id=post.id))


@router.get("/calendar", response_model=list[CalendarItem])
async def calendar(
    session: DbSession,
    context: Workspace_,
    start: datetime | None = None,
    end: datetime | None = None,
) -> list[CalendarItem]:
    context.require(Permission.POST_READ)
    window_start = start or datetime.now(UTC) - timedelta(days=30)
    window_end = end or datetime.now(UTC) + timedelta(days=60)

    rows = (
        await session.execute(
            select(PostTarget, Post)
            .join(Post, Post.id == PostTarget.post_id)
            .where(
                PostTarget.workspace_id == context.workspace_id,
                Post.deleted_at.is_(None),
                PostTarget.scheduled_at.is_not(None),
                PostTarget.scheduled_at >= window_start,
                PostTarget.scheduled_at <= window_end,
            )
            .order_by(PostTarget.scheduled_at)
        )
    ).all()

    return [
        CalendarItem(
            post_id=post.id,
            target_id=target.id,
            title=post.title or post.master_body[:60],
            platform=target.platform,
            color_slot=manifest_for(target.platform).color_slot,
            status=target.status,
            post_status=post.status,
            scheduled_at=target.scheduled_at,
            published_at=target.published_at,
            campaign_id=post.campaign_id,
            permalink=target.permalink,
        )
        for target, post in rows
    ]


@router.get("/{post_id}", response_model=PostDetail)
async def read_post(
    post_id: uuid.UUID, session: DbSession, context: Workspace_
) -> PostDetail:
    context.require(Permission.POST_READ)
    post = await post_service.load_post(
        session, workspace_id=context.workspace_id, post_id=post_id
    )
    return _detail(post)


@router.patch("/{post_id}", response_model=PostDetail)
async def update_post(
    post_id: uuid.UUID,
    payload: UpdatePostRequest,
    session: DbSession,
    context: Workspace_,
) -> PostDetail:
    context.require(Permission.POST_WRITE)
    post = await post_service.load_post(
        session, workspace_id=context.workspace_id, post_id=post_id
    )
    changes = payload.model_dump(
        exclude_unset=True, exclude={"version", "targets"}
    )
    await post_service.update_post(
        session,
        post=post,
        expected_version=payload.version,
        author_id=context.user.id,
        changes=changes,
        targets=[item.model_dump() for item in payload.targets]
        if payload.targets is not None
        else None,
    )
    await session.commit()
    return _detail(
        await post_service.load_post(session, workspace_id=context.workspace_id, post_id=post_id)
    )


@router.post("/{post_id}/preflight", response_model=PreflightResponse)
async def preflight(
    post_id: uuid.UUID, session: DbSession, context: Workspace_
) -> PreflightResponse:
    context.require(Permission.POST_READ)
    post = await post_service.load_post(
        session, workspace_id=context.workspace_id, post_id=post_id
    )
    report = await post_service.run_preflight(session, post)
    await session.commit()

    blocking_total = sum(
        1 for issues in report.values() for issue in issues if issue["severity"] == "error"
    )
    cost = sum(estimate_cost(target.platform, target.body) for target in post.targets)
    return PreflightResponse(
        targets={
            key: [PreflightIssue(**issue) for issue in issues] for key, issues in report.items()
        },
        blocking_total=blocking_total,
        estimated_cost_usd=round(cost, 4),
    )


@router.post("/{post_id}/submit", response_model=PostDetail)
async def submit(
    post_id: uuid.UUID,
    payload: SubmitRequest,
    session: DbSession,
    context: Workspace_,
) -> PostDetail:
    context.require(Permission.POST_SUBMIT)
    post = await post_service.load_post(
        session, workspace_id=context.workspace_id, post_id=post_id
    )
    await post_service.submit_for_review(
        session, post=post, actor_id=context.user.id, comment=payload.comment
    )
    await session.commit()
    return _detail(
        await post_service.load_post(session, workspace_id=context.workspace_id, post_id=post_id)
    )


@router.post("/{post_id}/decision", response_model=PostDetail)
async def decide(
    post_id: uuid.UUID,
    payload: DecisionRequest,
    session: DbSession,
    context: Workspace_,
) -> PostDetail:
    context.require(Permission.POST_APPROVE)
    if payload.action not in {
        ApprovalAction.APPROVED,
        ApprovalAction.REJECTED,
        ApprovalAction.CHANGES_REQUESTED,
        ApprovalAction.COMMENT,
    }:
        raise ConflictError("Unsupported decision")

    post = await post_service.load_post(
        session, workspace_id=context.workspace_id, post_id=post_id
    )
    await post_service.decide(
        session,
        post=post,
        actor_id=context.user.id,
        action=payload.action,
        comment=payload.comment,
    )
    await audit.record(
        session,
        action=f"post.{payload.action.value}",
        entity_type="post",
        entity_id=post.id,
        workspace_id=context.workspace_id,
        actor_id=context.user.id,
        actor_label=context.user.email,
    )
    await session.commit()
    return _detail(
        await post_service.load_post(session, workspace_id=context.workspace_id, post_id=post_id)
    )


@router.post("/{post_id}/schedule", response_model=PostDetail)
async def schedule(
    post_id: uuid.UUID,
    payload: ScheduleRequest,
    session: DbSession,
    context: Workspace_,
) -> PostDetail:
    context.require(Permission.POST_PUBLISH)
    post = await post_service.load_post(
        session, workspace_id=context.workspace_id, post_id=post_id
    )
    await post_service.schedule(
        session,
        post=post,
        when=payload.scheduled_at,
        require_approval=context.workspace.approval_required,
        actor_id=context.user.id,
    )
    await session.commit()
    return _detail(
        await post_service.load_post(session, workspace_id=context.workspace_id, post_id=post_id)
    )


@router.post("/{post_id}/unschedule", response_model=PostDetail)
async def unschedule(
    post_id: uuid.UUID, session: DbSession, context: Workspace_
) -> PostDetail:
    context.require(Permission.POST_PUBLISH)
    post = await post_service.load_post(
        session, workspace_id=context.workspace_id, post_id=post_id
    )
    await post_service.unschedule(session, post=post)
    await session.commit()
    return _detail(
        await post_service.load_post(session, workspace_id=context.workspace_id, post_id=post_id)
    )


@router.post("/{post_id}/duplicate", response_model=PostDetail, status_code=201)
async def duplicate(
    post_id: uuid.UUID, session: DbSession, context: Workspace_
) -> PostDetail:
    context.require(Permission.POST_WRITE)
    post = await post_service.load_post(
        session, workspace_id=context.workspace_id, post_id=post_id
    )
    clone = await post_service.duplicate(session, post=post, author_id=context.user.id)
    await session.commit()
    return _detail(
        await post_service.load_post(session, workspace_id=context.workspace_id, post_id=clone.id)
    )


@router.delete("/{post_id}", response_model=OkResponse)
async def delete_post(
    post_id: uuid.UUID, session: DbSession, context: Workspace_
) -> OkResponse:
    context.require(Permission.POST_DELETE)
    post = await post_service.load_post(
        session, workspace_id=context.workspace_id, post_id=post_id
    )
    if post.status in {PostStatus.PUBLISHING}:
        raise ConflictError("A post that is publishing cannot be deleted")
    await post_service.cancel(session, post=post)
    post.deleted_at = datetime.now(UTC)
    await session.commit()
    return OkResponse()


@router.post("/targets/{target_id}/retry", response_model=TargetOut)
async def retry_target(
    target_id: uuid.UUID, session: DbSession, context: Workspace_
) -> TargetOut:
    context.require(Permission.POST_PUBLISH)
    target = await session.scalar(
        select(PostTarget)
        .where(
            PostTarget.id == target_id,
            PostTarget.workspace_id == context.workspace_id,
        )
        .options(selectinload(PostTarget.media_links).selectinload(PostMedia.asset))
    )
    if target is None:
        raise NotFoundError("Target not found")
    await publishing_service.retry_target(session, target)
    await session.commit()
    return _target_out(target)


@router.post("/targets/{target_id}/reschedule", response_model=TargetOut)
async def reschedule_target(
    target_id: uuid.UUID,
    payload: RescheduleRequest,
    session: DbSession,
    context: Workspace_,
) -> TargetOut:
    context.require(Permission.POST_PUBLISH)
    target = await session.scalar(
        select(PostTarget)
        .where(
            PostTarget.id == target_id,
            PostTarget.workspace_id == context.workspace_id,
        )
        .options(selectinload(PostTarget.media_links).selectinload(PostMedia.asset))
    )
    if target is None:
        raise NotFoundError("Target not found")
    if target.status not in post_service.CANCELLABLE_TARGETS:
        raise ConflictError(f"A {target.status.value} target cannot be rescheduled")
    if payload.scheduled_at <= datetime.now(UTC):
        raise ConflictError("Pick a time in the future")

    target.scheduled_at = payload.scheduled_at
    target.status = TargetStatus.SCHEDULED
    target.next_attempt_at = None
    await session.commit()
    return _target_out(target)


@router.get("/targets/{target_id}/attempts", response_model=list[dict])
async def target_attempts(
    target_id: uuid.UUID, session: DbSession, context: Workspace_
) -> list[dict]:
    context.require(Permission.POST_READ)
    from app.models.telemetry import PublishAttempt

    owned = await session.scalar(
        select(func.count())
        .select_from(PostTarget)
        .where(
            PostTarget.id == target_id, PostTarget.workspace_id == context.workspace_id
        )
    )
    if not owned:
        raise NotFoundError("Target not found")

    rows = (
        await session.scalars(
            select(PublishAttempt)
            .where(PublishAttempt.post_target_id == target_id)
            .order_by(PublishAttempt.created_at.desc())
            .limit(50)
        )
    ).all()
    return [
        {
            "id": str(row.id),
            "attempt_no": row.attempt_no,
            "step": row.step,
            "succeeded": row.succeeded,
            "http_status": row.http_status,
            "error_class": row.error_class.value if row.error_class else None,
            "error_code": row.error_code,
            "error_message": row.error_message,
            "latency_ms": row.latency_ms,
            "retry_after_seconds": row.retry_after_seconds,
            "request": row.request_snapshot,
            "response": row.response_snapshot,
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]
