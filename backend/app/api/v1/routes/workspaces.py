from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Request, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import DbSession, Workspace_, client_ip
from app.core import timezones
from app.core.errors import ConflictError, NotFoundError, PermissionError_, ValidationError
from app.core.rbac import Permission, can_assign_role
from app.db.pagination import apply_keyset, build_page, clamp_limit
from app.models.enums import WorkspaceRole
from app.models.identity import AuditLog, Invitation, User, WorkspaceMember
from app.schemas.auth import (
    InviteOut,
    InviteRequest,
    MemberOut,
    UpdateRoleRequest,
    UpdateWorkspaceRequest,
    UserOut,
    WorkspaceOut,
)
from app.schemas.common import OkResponse, PageResponse
from app.services import audit
from app.services import auth as auth_service

router = APIRouter(prefix="/workspace", tags=["workspace"])


@router.get("", response_model=WorkspaceOut)
async def read_workspace(context: Workspace_) -> WorkspaceOut:
    return WorkspaceOut.model_validate(context.workspace)


@router.patch("", response_model=WorkspaceOut)
async def update_workspace(
    payload: UpdateWorkspaceRequest,
    session: DbSession,
    context: Workspace_,
) -> WorkspaceOut:
    context.require(Permission.WORKSPACE_MANAGE)
    workspace = context.workspace
    if payload.timezone is not None:
        timezones.validate(payload.timezone)
    changes: dict[str, object] = {}
    for field, value in payload.model_dump(exclude_unset=True).items():
        if value is not None and getattr(workspace, field) != value:
            changes[field] = value
            setattr(workspace, field, value)

    if changes:
        await audit.record(
            session,
            action="workspace.updated",
            entity_type="workspace",
            entity_id=workspace.id,
            workspace_id=workspace.id,
            actor_id=context.user.id,
            actor_label=context.user.email,
            changes=changes,
        )
    await session.commit()
    return WorkspaceOut.model_validate(workspace)


@router.get("/members", response_model=list[MemberOut])
async def list_members(
    session: DbSession,
    context: Workspace_,
) -> list[MemberOut]:
    context.require(Permission.MEMBER_READ)
    members = (
        await session.scalars(
            select(WorkspaceMember)
            .where(WorkspaceMember.workspace_id == context.workspace_id)
            .options(selectinload(WorkspaceMember.user))
            .order_by(WorkspaceMember.created_at)
        )
    ).all()
    return [
        MemberOut(
            id=member.id,
            user=UserOut.model_validate(member.user),
            role=member.role,
            created_at=member.created_at,
        )
        for member in members
    ]


@router.patch("/members/{member_id}", response_model=MemberOut)
async def update_member_role(
    member_id: uuid.UUID,
    payload: UpdateRoleRequest,
    session: DbSession,
    context: Workspace_,
) -> MemberOut:
    context.require(Permission.MEMBER_MANAGE)
    member = await session.scalar(
        select(WorkspaceMember)
        .where(
            WorkspaceMember.id == member_id,
            WorkspaceMember.workspace_id == context.workspace_id,
        )
        .options(selectinload(WorkspaceMember.user))
    )
    if member is None:
        raise NotFoundError("Member not found")

    if not can_assign_role(context.role, payload.role):
        raise PermissionError_(
            f"A {context.role.value} cannot assign the {payload.role.value} role"
        )
    if not can_assign_role(context.role, member.role):
        raise PermissionError_(f"A {context.role.value} cannot modify a {member.role.value}")

    if (
        member.role == WorkspaceRole.OWNER
        and payload.role != WorkspaceRole.OWNER
        and await auth_service.count_owners(session, context.workspace_id) <= 1
    ):
        raise ConflictError("A workspace must keep at least one owner")

    previous = member.role
    member.role = payload.role
    await audit.record(
        session,
        action="member.role_changed",
        entity_type="workspace_member",
        entity_id=member.id,
        workspace_id=context.workspace_id,
        actor_id=context.user.id,
        actor_label=context.user.email,
        changes={"from": previous.value, "to": payload.role.value},
    )
    await session.commit()
    return MemberOut(
        id=member.id,
        user=UserOut.model_validate(member.user),
        role=member.role,
        created_at=member.created_at,
    )


@router.delete("/members/{member_id}", response_model=OkResponse)
async def remove_member(
    member_id: uuid.UUID,
    session: DbSession,
    context: Workspace_,
) -> OkResponse:
    context.require(Permission.MEMBER_MANAGE)
    member = await session.get(WorkspaceMember, member_id)
    if member is None or member.workspace_id != context.workspace_id:
        raise NotFoundError("Member not found")
    if not can_assign_role(context.role, member.role):
        raise PermissionError_(f"A {context.role.value} cannot remove a {member.role.value}")
    if (
        member.role == WorkspaceRole.OWNER
        and await auth_service.count_owners(session, context.workspace_id) <= 1
    ):
        raise ConflictError("A workspace must keep at least one owner")

    await session.delete(member)
    await audit.record(
        session,
        action="member.removed",
        entity_type="workspace_member",
        entity_id=member_id,
        workspace_id=context.workspace_id,
        actor_id=context.user.id,
        actor_label=context.user.email,
    )
    await session.commit()
    return OkResponse()


@router.get("/invitations", response_model=list[InviteOut])
async def list_invitations(
    session: DbSession,
    context: Workspace_,
) -> list[InviteOut]:
    context.require(Permission.MEMBER_MANAGE)
    invitations = (
        await session.scalars(
            select(Invitation)
            .where(
                Invitation.workspace_id == context.workspace_id,
                Invitation.revoked_at.is_(None),
            )
            .order_by(Invitation.created_at.desc())
        )
    ).all()
    return [InviteOut.model_validate(invite) for invite in invitations]


@router.post("/invitations", status_code=status.HTTP_201_CREATED)
async def create_invitation(
    payload: InviteRequest,
    request: Request,
    session: DbSession,
    context: Workspace_,
) -> dict[str, object]:
    context.require(Permission.MEMBER_MANAGE)
    if not can_assign_role(context.role, payload.role):
        raise PermissionError_(
            f"A {context.role.value} cannot invite someone as {payload.role.value}"
        )

    raw_token, invitation = await auth_service.create_invitation(
        session,
        workspace_id=context.workspace_id,
        email=payload.email,
        role=payload.role,
        invited_by_id=context.user.id,
    )
    await audit.record(
        session,
        action="invitation.created",
        entity_type="invitation",
        entity_id=invitation.id,
        workspace_id=context.workspace_id,
        actor_id=context.user.id,
        actor_label=context.user.email,
        changes={"email": invitation.email, "role": payload.role.value},
        ip_address=client_ip(request),
    )
    await session.commit()
    return {
        "invitation": InviteOut.model_validate(invitation).model_dump(mode="json"),
        "accept_token": raw_token,
    }


@router.delete("/invitations/{invitation_id}", response_model=OkResponse)
async def revoke_invitation(
    invitation_id: uuid.UUID,
    session: DbSession,
    context: Workspace_,
) -> OkResponse:
    context.require(Permission.MEMBER_MANAGE)
    invitation = await session.get(Invitation, invitation_id)
    if invitation is None or invitation.workspace_id != context.workspace_id:
        raise NotFoundError("Invitation not found")
    if invitation.accepted_at is not None:
        raise ValidationError("That invitation was already accepted")
    invitation.revoked_at = datetime.now(UTC)
    await session.commit()
    return OkResponse()


@router.get("/audit", response_model=PageResponse[dict])
async def list_audit(
    session: DbSession,
    context: Workspace_,
    cursor: str | None = None,
    limit: int = 25,
) -> PageResponse[dict]:
    context.require(Permission.AUDIT_READ)
    bounded = clamp_limit(limit)
    statement = apply_keyset(
        select(AuditLog).where(AuditLog.workspace_id == context.workspace_id),
        AuditLog.created_at,
        AuditLog.id,
        cursor,
        bounded,
    )
    rows = list((await session.scalars(statement)).all())
    page = build_page(rows, bounded)
    return PageResponse[dict](
        items=[
            {
                "id": str(row.id),
                "action": row.action,
                "entity_type": row.entity_type,
                "entity_id": row.entity_id,
                "actor_label": row.actor_label,
                "changes": row.changes,
                "created_at": row.created_at.isoformat(),
            }
            for row in page.items
        ],
        next_cursor=page.next_cursor,
        has_more=page.has_more,
    )


@router.get("/users/search", response_model=list[UserOut])
async def search_users(
    q: str,
    session: DbSession,
    context: Workspace_,
) -> list[UserOut]:
    context.require(Permission.MEMBER_MANAGE)
    if len(q.strip()) < 2:
        raise ValidationError("Search needs at least 2 characters")
    users = (
        await session.scalars(
            select(User)
            .join(WorkspaceMember, WorkspaceMember.user_id == User.id)
            .where(
                WorkspaceMember.workspace_id == context.workspace_id,
                User.email.ilike(f"%{q.strip().lower()}%"),
            )
            .limit(10)
        )
    ).all()
    return [UserOut.model_validate(user) for user in users]
