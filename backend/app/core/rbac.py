from __future__ import annotations

from enum import StrEnum

from app.core.errors import PermissionError_
from app.models.enums import WorkspaceRole


class Permission(StrEnum):
    POST_READ = "post:read"
    POST_WRITE = "post:write"
    POST_DELETE = "post:delete"
    POST_SUBMIT = "post:submit"
    POST_APPROVE = "post:approve"
    POST_PUBLISH = "post:publish"
    MEDIA_READ = "media:read"
    MEDIA_WRITE = "media:write"
    MEDIA_DELETE = "media:delete"
    ACCOUNT_READ = "account:read"
    ACCOUNT_MANAGE = "account:manage"
    INBOX_READ = "inbox:read"
    INBOX_REPLY = "inbox:reply"
    INBOX_MODERATE = "inbox:moderate"
    AUTOMATION_READ = "automation:read"
    AUTOMATION_MANAGE = "automation:manage"
    ANALYTICS_READ = "analytics:read"
    AI_USE = "ai:use"
    SETTINGS_READ = "settings:read"
    SETTINGS_MANAGE = "settings:manage"
    MEMBER_READ = "member:read"
    MEMBER_MANAGE = "member:manage"
    AUDIT_READ = "audit:read"
    WORKSPACE_MANAGE = "workspace:manage"
    WORKSPACE_DELETE = "workspace:delete"


_VIEWER = frozenset(
    {
        Permission.POST_READ,
        Permission.MEDIA_READ,
        Permission.ACCOUNT_READ,
        Permission.INBOX_READ,
        Permission.AUTOMATION_READ,
        Permission.ANALYTICS_READ,
        Permission.SETTINGS_READ,
        Permission.MEMBER_READ,
    }
)

_APPROVER = _VIEWER | {
    Permission.POST_APPROVE,
    Permission.INBOX_REPLY,
}

_EDITOR = _VIEWER | {
    Permission.POST_WRITE,
    Permission.POST_DELETE,
    Permission.POST_SUBMIT,
    Permission.MEDIA_WRITE,
    Permission.MEDIA_DELETE,
    Permission.INBOX_REPLY,
    Permission.AI_USE,
}

_ADMIN = (
    _EDITOR
    | _APPROVER
    | {
        Permission.POST_PUBLISH,
        Permission.ACCOUNT_MANAGE,
        Permission.INBOX_MODERATE,
        Permission.AUTOMATION_MANAGE,
        Permission.SETTINGS_MANAGE,
        Permission.MEMBER_MANAGE,
        Permission.AUDIT_READ,
        Permission.WORKSPACE_MANAGE,
    }
)

_OWNER = _ADMIN | {Permission.WORKSPACE_DELETE}

ROLE_PERMISSIONS: dict[WorkspaceRole, frozenset[Permission]] = {
    WorkspaceRole.VIEWER: frozenset(_VIEWER),
    WorkspaceRole.APPROVER: frozenset(_APPROVER),
    WorkspaceRole.EDITOR: frozenset(_EDITOR),
    WorkspaceRole.ADMIN: frozenset(_ADMIN),
    WorkspaceRole.OWNER: frozenset(_OWNER),
}

ROLE_RANK: dict[WorkspaceRole, int] = {
    WorkspaceRole.VIEWER: 0,
    WorkspaceRole.APPROVER: 1,
    WorkspaceRole.EDITOR: 2,
    WorkspaceRole.ADMIN: 3,
    WorkspaceRole.OWNER: 4,
}


def permissions_for(role: WorkspaceRole) -> frozenset[Permission]:
    return ROLE_PERMISSIONS[role]


def has_permission(role: WorkspaceRole, permission: Permission) -> bool:
    return permission in ROLE_PERMISSIONS[role]


def require(role: WorkspaceRole, permission: Permission) -> None:
    if not has_permission(role, permission):
        raise PermissionError_(
            f"Role {role.value} cannot perform {permission.value}",
            details={"required_permission": permission.value, "role": role.value},
        )


def can_assign_role(actor: WorkspaceRole, target: WorkspaceRole) -> bool:
    if not has_permission(actor, Permission.MEMBER_MANAGE):
        return False
    return ROLE_RANK[actor] >= ROLE_RANK[target]


def _self_check() -> None:
    assert has_permission(WorkspaceRole.VIEWER, Permission.POST_READ)
    assert not has_permission(WorkspaceRole.VIEWER, Permission.POST_WRITE)

    assert has_permission(WorkspaceRole.EDITOR, Permission.POST_WRITE)
    assert not has_permission(WorkspaceRole.EDITOR, Permission.POST_APPROVE), (
        "an editor approving their own work defeats the approval workflow"
    )
    assert not has_permission(WorkspaceRole.EDITOR, Permission.POST_PUBLISH)
    assert not has_permission(WorkspaceRole.EDITOR, Permission.ACCOUNT_MANAGE)

    assert has_permission(WorkspaceRole.APPROVER, Permission.POST_APPROVE)
    assert not has_permission(WorkspaceRole.APPROVER, Permission.POST_WRITE)

    assert has_permission(WorkspaceRole.ADMIN, Permission.POST_APPROVE)
    assert has_permission(WorkspaceRole.ADMIN, Permission.POST_WRITE)
    assert has_permission(WorkspaceRole.ADMIN, Permission.MEMBER_MANAGE)
    assert not has_permission(WorkspaceRole.ADMIN, Permission.WORKSPACE_DELETE)

    assert permissions_for(WorkspaceRole.OWNER) == frozenset(Permission)

    for role in WorkspaceRole:
        assert permissions_for(WorkspaceRole.VIEWER) <= permissions_for(role) or role == WorkspaceRole.VIEWER

    assert can_assign_role(WorkspaceRole.OWNER, WorkspaceRole.ADMIN)
    assert can_assign_role(WorkspaceRole.ADMIN, WorkspaceRole.EDITOR)
    assert not can_assign_role(WorkspaceRole.ADMIN, WorkspaceRole.OWNER), (
        "an admin must not be able to promote anyone to owner"
    )
    assert not can_assign_role(WorkspaceRole.EDITOR, WorkspaceRole.VIEWER)

    try:
        require(WorkspaceRole.VIEWER, Permission.POST_WRITE)
    except PermissionError_ as exc:
        assert exc.status_code == 403
        assert exc.details["required_permission"] == "post:write"
    else:
        raise AssertionError("require must raise for a missing permission")

    print("rbac self-check passed")


if __name__ == "__main__":
    _self_check()
