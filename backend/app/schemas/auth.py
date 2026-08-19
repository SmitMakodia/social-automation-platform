from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

from app.models.enums import WorkspaceRole
from app.schemas.common import ApiModel


class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=160)
    password: str = Field(min_length=10, max_length=200)
    workspace_name: str = Field(min_length=1, max_length=160)
    timezone: str = Field(default="UTC", max_length=64)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=10, max_length=200)


class UserOut(ApiModel):
    id: uuid.UUID
    email: str
    full_name: str
    avatar_url: str | None = None
    timezone: str
    last_login_at: datetime | None = None


class WorkspaceOut(ApiModel):
    id: uuid.UUID
    name: str
    slug: str
    timezone: str
    approval_required: bool
    brand_voice: str | None = None


class MembershipOut(ApiModel):
    workspace: WorkspaceOut
    role: WorkspaceRole


class SessionOut(BaseModel):
    user: UserOut
    workspaces: list[MembershipOut]
    active_workspace_id: uuid.UUID | None = None
    permissions: list[str] = Field(default_factory=list)
    impersonating: UserOut | None = None


class MemberOut(ApiModel):
    id: uuid.UUID
    user: UserOut
    role: WorkspaceRole
    created_at: datetime


class InviteRequest(BaseModel):
    email: EmailStr
    role: WorkspaceRole


class InviteOut(ApiModel):
    id: uuid.UUID
    email: str
    role: WorkspaceRole
    expires_at: datetime
    accepted_at: datetime | None = None


class AcceptInviteRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    full_name: str | None = Field(default=None, max_length=160)
    password: str | None = Field(default=None, min_length=10, max_length=200)


class UpdateRoleRequest(BaseModel):
    role: WorkspaceRole


class UpdateWorkspaceRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    timezone: str | None = Field(default=None, max_length=64)
    approval_required: bool | None = None
    brand_voice: str | None = Field(default=None, max_length=4000)
