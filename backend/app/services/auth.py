from __future__ import annotations

import re
import unicodedata
import uuid
from datetime import UTC, datetime, timedelta
from functools import lru_cache

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import security
from app.core.config import settings
from app.core.errors import AuthenticationError, ConflictError, NotFoundError, ValidationError
from app.models.enums import WorkspaceRole
from app.models.identity import Invitation, User, UserSession, Workspace, WorkspaceMember
from app.services import audit

INVITE_TTL_DAYS = 14
_SLUG_STRIP = re.compile(r"[^a-z0-9]+")


@lru_cache(maxsize=1)
def _timing_decoy() -> str:
    return security.hash_password("timing-decoy-password-42")


def slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    slug = _SLUG_STRIP.sub("-", normalized.lower()).strip("-")
    return slug or "workspace"


async def unique_slug(session: AsyncSession, name: str) -> str:
    base = slugify(name)[:60]
    candidate = base
    suffix = 2
    while True:
        exists = await session.scalar(select(Workspace.id).where(Workspace.slug == candidate))
        if exists is None:
            return candidate
        candidate = f"{base}-{suffix}"
        suffix += 1


def normalize_email(email: str) -> str:
    return email.strip().lower()


async def register(
    session: AsyncSession,
    *,
    email: str,
    full_name: str,
    password: str,
    workspace_name: str,
    timezone: str = "UTC",
    ip_address: str | None = None,
) -> tuple[User, Workspace]:
    normalized = normalize_email(email)
    existing = await session.scalar(select(User.id).where(User.email == normalized))
    if existing is not None:
        raise ConflictError("An account with that email already exists", details={"field": "email"})

    user = User(
        email=normalized,
        full_name=full_name.strip(),
        password_hash=security.hash_password(password),
        timezone=timezone,
    )
    session.add(user)
    await session.flush()

    workspace = Workspace(
        name=workspace_name.strip(),
        slug=await unique_slug(session, workspace_name),
        timezone=timezone,
    )
    session.add(workspace)
    await session.flush()

    session.add(
        WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role=WorkspaceRole.OWNER)
    )
    await audit.record(
        session,
        action="user.registered",
        entity_type="user",
        entity_id=user.id,
        workspace_id=workspace.id,
        actor_id=user.id,
        actor_label=normalized,
        ip_address=ip_address,
    )
    await session.flush()
    return user, workspace


async def authenticate(
    session: AsyncSession, *, email: str, password: str
) -> User:
    normalized = normalize_email(email)
    user = await session.scalar(select(User).where(User.email == normalized))

    if user is None:
        security.verify_password(password, _timing_decoy())
        raise AuthenticationError("Invalid email or password")

    if security.is_locked_out(user.failed_login_count, user.locked_until):
        raise AuthenticationError(
            "Account temporarily locked after repeated failed sign-ins",
            code="account_locked",
        )

    if not user.is_active or user.deleted_at is not None:
        raise AuthenticationError("Account is disabled")

    if not security.verify_password(password, user.password_hash):
        user.failed_login_count += 1
        user.locked_until = security.next_lockout(user.failed_login_count)
        raise AuthenticationError("Invalid email or password")

    if security.needs_rehash(user.password_hash):
        user.password_hash = security.hash_password(password)

    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = datetime.now(UTC)
    return user


async def create_session(
    session: AsyncSession,
    *,
    user: User,
    ip_address: str | None = None,
    user_agent: str | None = None,
    impersonated_by_id: uuid.UUID | None = None,
) -> tuple[str, UserSession]:
    raw, token_hash = security.generate_token()
    record = UserSession(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=datetime.now(UTC) + timedelta(hours=settings.session_ttl_hours),
        ip_address=ip_address,
        user_agent=(user_agent or "")[:400] or None,
        impersonated_by_id=impersonated_by_id,
    )
    session.add(record)
    await session.flush()
    return raw, record


async def resolve_session_record(
    session: AsyncSession, raw_token: str
) -> UserSession | None:
    token_hash = security.hash_token(raw_token)
    return await session.scalar(
        select(UserSession).where(
            UserSession.token_hash == token_hash,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > datetime.now(UTC),
        )
    )


async def resolve_session(session: AsyncSession, raw_token: str) -> User | None:
    token_hash = security.hash_token(raw_token)
    record = await session.scalar(
        select(UserSession).where(
            UserSession.token_hash == token_hash,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > datetime.now(UTC),
        )
    )
    if record is None:
        return None

    user = await session.get(User, record.user_id)
    if user is None or not user.is_active or user.deleted_at is not None:
        return None

    now = datetime.now(UTC)
    if record.last_seen_at is None or (now - record.last_seen_at) > timedelta(minutes=5):
        record.last_seen_at = now
    return user


async def revoke_session(session: AsyncSession, raw_token: str) -> None:
    token_hash = security.hash_token(raw_token)
    record = await session.scalar(
        select(UserSession).where(UserSession.token_hash == token_hash)
    )
    if record is not None and record.revoked_at is None:
        record.revoked_at = datetime.now(UTC)


async def revoke_all_sessions(session: AsyncSession, user_id: uuid.UUID) -> int:
    records = (
        await session.scalars(
            select(UserSession).where(
                UserSession.user_id == user_id, UserSession.revoked_at.is_(None)
            )
        )
    ).all()
    now = datetime.now(UTC)
    for record in records:
        record.revoked_at = now
    return len(records)


async def change_password(
    session: AsyncSession, *, user: User, current_password: str, new_password: str
) -> None:
    if not security.verify_password(current_password, user.password_hash):
        raise AuthenticationError("Current password is incorrect")
    if current_password == new_password:
        raise ValidationError("New password must differ from the current password")
    user.password_hash = security.hash_password(new_password)
    await revoke_all_sessions(session, user.id)


async def memberships_for(session: AsyncSession, user_id: uuid.UUID) -> list[WorkspaceMember]:
    result = await session.scalars(
        select(WorkspaceMember)
        .where(WorkspaceMember.user_id == user_id)
        .options(selectinload(WorkspaceMember.workspace))
        .order_by(WorkspaceMember.created_at)
    )
    return [m for m in result.all() if m.workspace.deleted_at is None]


async def membership_for(
    session: AsyncSession, *, user_id: uuid.UUID, workspace_id: uuid.UUID
) -> WorkspaceMember | None:
    return await session.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.user_id == user_id,
            WorkspaceMember.workspace_id == workspace_id,
        )
    )


async def create_invitation(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    email: str,
    role: WorkspaceRole,
    invited_by_id: uuid.UUID,
) -> tuple[str, Invitation]:
    normalized = normalize_email(email)

    already_member = await session.scalar(
        select(WorkspaceMember.id)
        .join(User, User.id == WorkspaceMember.user_id)
        .where(WorkspaceMember.workspace_id == workspace_id, User.email == normalized)
    )
    if already_member is not None:
        raise ConflictError("That person is already a member of this workspace")

    pending = await session.scalar(
        select(Invitation).where(
            Invitation.workspace_id == workspace_id,
            Invitation.email == normalized,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
            Invitation.expires_at > datetime.now(UTC),
        )
    )
    if pending is not None:
        pending.revoked_at = datetime.now(UTC)

    raw, token_hash = security.generate_token()
    invitation = Invitation(
        workspace_id=workspace_id,
        email=normalized,
        role=role,
        token_hash=token_hash,
        invited_by_id=invited_by_id,
        expires_at=datetime.now(UTC) + timedelta(days=INVITE_TTL_DAYS),
    )
    session.add(invitation)
    await session.flush()
    return raw, invitation


async def accept_invitation(
    session: AsyncSession,
    *,
    raw_token: str,
    full_name: str | None = None,
    password: str | None = None,
) -> tuple[User, WorkspaceMember]:
    token_hash = security.hash_token(raw_token)
    invitation = await session.scalar(
        select(Invitation).where(Invitation.token_hash == token_hash)
    )
    if invitation is None:
        raise NotFoundError("Invitation not found")
    if invitation.revoked_at is not None:
        raise ValidationError("This invitation was revoked")
    if invitation.accepted_at is not None:
        raise ConflictError("This invitation was already accepted")
    if invitation.expires_at <= datetime.now(UTC):
        raise ValidationError("This invitation has expired")

    user = await session.scalar(select(User).where(User.email == invitation.email))
    if user is None:
        if not password or not full_name:
            raise ValidationError(
                "New members must supply a name and password",
                details={"fields": ["full_name", "password"]},
            )
        user = User(
            email=invitation.email,
            full_name=full_name.strip(),
            password_hash=security.hash_password(password),
        )
        session.add(user)
        await session.flush()

    existing = await membership_for(
        session, user_id=user.id, workspace_id=invitation.workspace_id
    )
    if existing is not None:
        invitation.accepted_at = datetime.now(UTC)
        return user, existing

    member = WorkspaceMember(
        workspace_id=invitation.workspace_id, user_id=user.id, role=invitation.role
    )
    session.add(member)
    invitation.accepted_at = datetime.now(UTC)
    await session.flush()
    return user, member


async def count_owners(session: AsyncSession, workspace_id: uuid.UUID) -> int:
    return (
        await session.scalar(
            select(func.count())
            .select_from(WorkspaceMember)
            .where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.role == WorkspaceRole.OWNER,
            )
        )
    ) or 0
