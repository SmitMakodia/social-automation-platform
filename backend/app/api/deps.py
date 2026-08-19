from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import AuthenticationError, NotFoundError
from app.core.log import workspace_id_var
from app.core.rbac import Permission, permissions_for, require
from app.db.session import get_db
from app.models.enums import WorkspaceRole
from app.models.identity import User, Workspace
from app.services import auth as auth_service

DbSession = Annotated[AsyncSession, Depends(get_db)]

WORKSPACE_HEADER = "x-workspace-id"


async def get_current_user(request: Request, session: DbSession) -> User:
    raw_token = request.cookies.get(settings.session_cookie_name)
    if not raw_token:
        raise AuthenticationError("Sign-in required")

    user = await auth_service.resolve_session(session, raw_token)
    if user is None:
        raise AuthenticationError("Session expired or invalid")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


@dataclass(slots=True)
class WorkspaceContext:
    user: User
    workspace: Workspace
    role: WorkspaceRole

    @property
    def workspace_id(self) -> uuid.UUID:
        return self.workspace.id

    @property
    def permissions(self) -> list[str]:
        return sorted(permission.value for permission in permissions_for(self.role))

    def require(self, permission: Permission) -> None:
        require(self.role, permission)


async def get_workspace_context(
    session: DbSession,
    user: CurrentUser,
    x_workspace_id: Annotated[str | None, Header(alias=WORKSPACE_HEADER)] = None,
) -> WorkspaceContext:
    memberships = await auth_service.memberships_for(session, user.id)
    if not memberships:
        raise NotFoundError("You do not belong to any workspace")

    selected = memberships[0]
    if x_workspace_id:
        try:
            wanted = uuid.UUID(x_workspace_id)
        except ValueError as exc:
            raise NotFoundError("Unknown workspace") from exc
        match = next((m for m in memberships if m.workspace_id == wanted), None)
        if match is None:
            raise NotFoundError("Unknown workspace")
        selected = match

    workspace_id_var.set(str(selected.workspace_id))
    return WorkspaceContext(user=user, workspace=selected.workspace, role=selected.role)


Workspace_ = Annotated[WorkspaceContext, Depends(get_workspace_context)]


def client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return request.client.host if request.client else None
