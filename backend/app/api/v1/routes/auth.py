from __future__ import annotations

import uuid

from fastapi import APIRouter, Request, Response, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession, Workspace_, client_ip
from app.core.config import settings
from app.core.errors import ConflictError, NotFoundError, PermissionError_
from app.core.rbac import ROLE_RANK, Permission
from app.models.identity import User, WorkspaceMember
from app.schemas.auth import (
    AcceptInviteRequest,
    ChangePasswordRequest,
    LoginRequest,
    MembershipOut,
    RegisterRequest,
    SessionOut,
    UserOut,
    WorkspaceOut,
)
from app.schemas.common import OkResponse
from app.services import audit
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_session_cookie(response: Response, raw_token: str) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
        path="/",
    )


async def _build_session(session, user, impersonator=None) -> SessionOut:
    memberships = await auth_service.memberships_for(session, user.id)
    from app.core.rbac import permissions_for

    active = memberships[0] if memberships else None
    return SessionOut(
        user=UserOut.model_validate(user),
        workspaces=[
            MembershipOut(workspace=WorkspaceOut.model_validate(m.workspace), role=m.role)
            for m in memberships
        ],
        active_workspace_id=active.workspace_id if active else None,
        permissions=sorted(p.value for p in permissions_for(active.role)) if active else [],
        impersonating=UserOut.model_validate(impersonator) if impersonator else None,
    )


async def _impersonator(session, request: Request):
    raw_token = request.cookies.get(settings.session_cookie_name)
    if not raw_token:
        return None
    record = await auth_service.resolve_session_record(session, raw_token)
    if record is None or record.impersonated_by_id is None:
        return None
    return await session.get(User, record.impersonated_by_id)


@router.post("/register", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest, request: Request, response: Response, session: DbSession
) -> SessionOut:
    user, _workspace = await auth_service.register(
        session,
        email=payload.email,
        full_name=payload.full_name,
        password=payload.password,
        workspace_name=payload.workspace_name,
        timezone=payload.timezone,
        ip_address=client_ip(request),
    )
    raw_token, _ = await auth_service.create_session(
        session,
        user=user,
        ip_address=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    await session.commit()
    _set_session_cookie(response, raw_token)
    return await _build_session(session, user)


@router.post("/login", response_model=SessionOut)
async def login(
    payload: LoginRequest, request: Request, response: Response, session: DbSession
) -> SessionOut:
    try:
        user = await auth_service.authenticate(
            session, email=payload.email, password=payload.password
        )
    except Exception:
        await session.commit()
        raise

    raw_token, _ = await auth_service.create_session(
        session,
        user=user,
        ip_address=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    await session.commit()
    _set_session_cookie(response, raw_token)
    return await _build_session(session, user)


@router.post("/logout", response_model=OkResponse)
async def logout(request: Request, response: Response, session: DbSession) -> OkResponse:
    raw_token = request.cookies.get(settings.session_cookie_name)
    if raw_token:
        await auth_service.revoke_session(session, raw_token)
        await session.commit()
    response.delete_cookie(settings.session_cookie_name, path="/")
    return OkResponse()


@router.get("/session", response_model=SessionOut)
async def current_session(
    user: CurrentUser, session: DbSession, request: Request
) -> SessionOut:
    impersonator = await _impersonator(session, request)
    await session.commit()
    return await _build_session(session, user, impersonator)


@router.post("/impersonate/stop", response_model=SessionOut)
async def stop_impersonating(
    request: Request, response: Response, session: DbSession, user: CurrentUser
) -> SessionOut:
    original = await _impersonator(session, request)
    if original is None:
        raise ConflictError("This session is not viewing as anyone else")

    raw_token = request.cookies.get(settings.session_cookie_name)
    if raw_token:
        await auth_service.revoke_session(session, raw_token)

    new_token, _ = await auth_service.create_session(
        session,
        user=original,
        ip_address=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    await audit.record(
        session,
        action="user.impersonation_stopped",
        entity_type="user",
        entity_id=user.id,
        actor_id=original.id,
        actor_label=original.email,
        changes={"was_viewing_as": user.email},
        ip_address=client_ip(request),
    )
    await session.commit()
    _set_session_cookie(response, new_token)
    return await _build_session(session, original)


@router.post("/impersonate/{user_id}", response_model=SessionOut)
async def impersonate(
    user_id: uuid.UUID,
    request: Request,
    response: Response,
    session: DbSession,
    context: Workspace_,
) -> SessionOut:
    context.require(Permission.MEMBER_MANAGE)

    already = await _impersonator(session, request)
    if already is not None:
        raise ConflictError(
            "You are already viewing as someone else. Return to your own account first."
        )

    membership = await session.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == context.workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )
    if membership is None:
        raise NotFoundError("That person is not a member of this workspace")

    if user_id == context.user.id:
        raise ConflictError("You are already signed in as yourself")

    if ROLE_RANK[membership.role] > ROLE_RANK[context.role]:
        raise PermissionError_(
            f"A {context.role.value} cannot view as a {membership.role.value}"
        )

    target = await session.get(User, user_id)
    if target is None or not target.is_active:
        raise NotFoundError("That account is not available")

    raw_token = request.cookies.get(settings.session_cookie_name)
    if raw_token:
        await auth_service.revoke_session(session, raw_token)

    new_token, _ = await auth_service.create_session(
        session,
        user=target,
        ip_address=client_ip(request),
        user_agent=request.headers.get("user-agent"),
        impersonated_by_id=context.user.id,
    )
    await audit.record(
        session,
        action="user.impersonation_started",
        entity_type="user",
        entity_id=target.id,
        workspace_id=context.workspace_id,
        actor_id=context.user.id,
        actor_label=context.user.email,
        changes={"viewing_as": target.email, "role": membership.role.value},
        ip_address=client_ip(request),
    )
    await session.commit()
    _set_session_cookie(response, new_token)
    return await _build_session(session, target, context.user)


@router.post("/password", response_model=OkResponse)
async def change_password(
    payload: ChangePasswordRequest, response: Response, user: CurrentUser, session: DbSession
) -> OkResponse:
    await auth_service.change_password(
        session,
        user=user,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )
    await session.commit()
    response.delete_cookie(settings.session_cookie_name, path="/")
    return OkResponse()


@router.post("/invitations/accept", response_model=SessionOut)
async def accept_invitation(
    payload: AcceptInviteRequest, request: Request, response: Response, session: DbSession
) -> SessionOut:
    user, _member = await auth_service.accept_invitation(
        session,
        raw_token=payload.token,
        full_name=payload.full_name,
        password=payload.password,
    )
    raw_token, _ = await auth_service.create_session(
        session,
        user=user,
        ip_address=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    await session.commit()
    _set_session_cookie(response, raw_token)
    return await _build_session(session, user)


@router.get("/permissions", response_model=list[str])
async def my_permissions(context: Workspace_) -> list[str]:
    return context.permissions
