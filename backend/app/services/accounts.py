from __future__ import annotations

import base64
import hashlib
import secrets
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import cache
from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.core.log import get_logger
from app.models.connections import PlatformTarget, SocialAccount
from app.models.enums import AccountHealth, Platform
from app.models.identity import Workspace
from app.platforms import registry
from app.platforms.base import PlatformError
from app.services import audit, tokens

logger = get_logger("accounts")

STATE_TTL_SECONDS = 900
STATE_PREFIX = "oauth:state:"


WORKSPACE_TOKEN = "{workspace}"


def _personalise(value: str, workspace: Workspace | None) -> str:
    if WORKSPACE_TOKEN not in value:
        return value
    if workspace is None:
        return value.replace(WORKSPACE_TOKEN, "workspace")
    if value.startswith(WORKSPACE_TOKEN + "_"):
        return value.replace(WORKSPACE_TOKEN, workspace.slug.replace("-", "_"))
    return value.replace(WORKSPACE_TOKEN, workspace.name)


def _pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:128]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return verifier, challenge


async def begin_connect(
    *, platform: Platform, workspace_id: uuid.UUID, user_id: uuid.UUID
) -> str:
    adapter = registry.adapter_for(platform)
    nonce = secrets.token_urlsafe(24)
    verifier, challenge = _pkce_pair()

    await cache.set_json(
        f"{STATE_PREFIX}{nonce}",
        {
            "platform": platform.value,
            "workspace_id": str(workspace_id),
            "user_id": str(user_id),
            "code_verifier": verifier,
            "created_at": datetime.now(UTC).isoformat(),
        },
        STATE_TTL_SECONDS,
    )
    return adapter.authorize_url(state=nonce, code_challenge=challenge)


async def complete_connect(
    session: AsyncSession, *, state: str, code: str
) -> SocialAccount:
    stored = await cache.take_json(f"{STATE_PREFIX}{state}")
    if stored is None:
        raise ValidationError(
            "This connection link expired or was already used. Start the connection again.",
            code="oauth_state_invalid",
        )

    platform = Platform(stored["platform"])
    workspace_id = uuid.UUID(stored["workspace_id"])
    user_id = uuid.UUID(stored["user_id"])
    adapter = registry.adapter_for(platform)

    bundle, profile = await adapter.exchange_code(
        code=code, code_verifier=stored.get("code_verifier")
    )
    health = await adapter.validate(bundle)

    workspace = await session.get(Workspace, workspace_id)
    profile.handle = _personalise(profile.handle, workspace)
    profile.display_name = _personalise(profile.display_name, workspace)

    account = await session.scalar(
        select(SocialAccount)
        .where(
            SocialAccount.workspace_id == workspace_id,
            SocialAccount.platform == platform,
            SocialAccount.external_id == profile.external_id,
        )
        .options(selectinload(SocialAccount.token))
    )

    if account is None:
        account = SocialAccount(
            workspace_id=workspace_id,
            platform=platform,
            external_id=profile.external_id,
            handle=profile.handle,
            display_name=profile.display_name,
            connected_by_id=user_id,
        )
        session.add(account)
        await session.flush()

    account.handle = profile.handle
    account.display_name = profile.display_name
    account.avatar_url = profile.avatar_url
    account.profile_url = profile.profile_url
    account.granted_scopes = health.granted_scopes or list(bundle.scopes)
    account.missing_scopes = health.missing_scopes
    account.health = health.health
    account.health_detail = health.detail
    account.is_mock = registry.uses_mock(platform)
    account.is_enabled = True
    account.last_validated_at = datetime.now(UTC)
    account.metadata_json = {**(account.metadata_json or {}), **profile.extra}

    existing_token = await tokens.load_record(session, account)
    record = tokens.store_bundle(account, bundle, existing_token)
    if existing_token is None:
        session.add(record)

    await session.flush()
    await sync_targets(session, account, bundle)

    await audit.record(
        session,
        action="account.connected",
        entity_type="social_account",
        entity_id=account.id,
        workspace_id=workspace_id,
        actor_id=user_id,
        changes={"platform": platform.value, "handle": profile.handle},
    )
    await cache.delete(f"accounts:{workspace_id}")
    return account


async def sync_targets(
    session: AsyncSession, account: SocialAccount, bundle: Any | None = None
) -> list[PlatformTarget]:
    adapter = registry.adapter_for(account.platform)
    token = bundle or await tokens.usable_bundle(session, account)

    try:
        remote = await adapter.list_targets(token)
    except PlatformError as exc:
        logger.warning(
            "target_sync_failed", platform=account.platform.value, error=exc.message
        )
        return []

    existing = {
        (target.kind, target.external_id): target
        for target in (
            await session.scalars(
                select(PlatformTarget).where(PlatformTarget.social_account_id == account.id)
            )
        ).all()
    }

    workspace = await session.get(Workspace, account.workspace_id)

    result: list[PlatformTarget] = []
    for item in remote:
        item.name = _personalise(item.name, workspace)
        key = (item.kind, item.external_id)
        target = existing.get(key)
        if target is None:
            target = PlatformTarget(
                social_account_id=account.id,
                kind=item.kind,
                external_id=item.external_id,
            )
            session.add(target)
        target.name = item.name
        target.is_default = item.is_default
        target.metadata_json = item.metadata
        result.append(target)

    await session.flush()
    return result


async def refresh_health(session: AsyncSession, account: SocialAccount) -> SocialAccount:
    adapter = registry.adapter_for(account.platform)
    try:
        bundle = await tokens.usable_bundle(session, account)
        report = await adapter.validate(bundle)
    except PlatformError as exc:
        account.health = (
            AccountHealth.NEEDS_RECONNECT
            if exc.should_disconnect_account
            else AccountHealth.DEGRADED
        )
        account.health_detail = exc.message
        account.last_validated_at = datetime.now(UTC)
        return account

    account.health = report.health
    account.health_detail = report.detail
    account.granted_scopes = report.granted_scopes
    account.missing_scopes = report.missing_scopes
    account.last_validated_at = datetime.now(UTC)
    return account


async def disconnect(
    session: AsyncSession, *, account: SocialAccount, actor_id: uuid.UUID, purge: bool = False
) -> None:
    from app.models.content import PostTarget

    post_count = (
        await session.scalar(
            select(func.count())
            .select_from(PostTarget)
            .where(PostTarget.social_account_id == account.id)
        )
    ) or 0

    workspace_id = account.workspace_id
    handle = account.handle
    platform = account.platform

    if purge:
        if post_count:
            raise ConflictError(
                "This account has published history. Disconnect it instead of deleting, "
                "or the analytics for those posts are lost.",
                details={"post_count": post_count},
            )
        await session.delete(account)
    else:
        account.token = None
        account.is_enabled = False
        account.health = AccountHealth.REVOKED
        account.health_detail = "Disconnected by an administrator"
        account.granted_scopes = []

    await audit.record(
        session,
        action="account.purged" if purge else "account.disconnected",
        entity_type="social_account",
        entity_id=account.id,
        workspace_id=workspace_id,
        actor_id=actor_id,
        changes={"platform": platform.value, "handle": handle, "post_count": post_count},
    )
    await cache.delete(f"accounts:{workspace_id}")


async def list_accounts(
    session: AsyncSession, workspace_id: uuid.UUID
) -> list[SocialAccount]:
    return list(
        (
            await session.scalars(
                select(SocialAccount)
                .where(SocialAccount.workspace_id == workspace_id)
                .options(
                    selectinload(SocialAccount.token),
                    selectinload(SocialAccount.targets),
                )
                .order_by(SocialAccount.platform, SocialAccount.handle)
            )
        ).all()
    )


async def get_account(
    session: AsyncSession, *, workspace_id: uuid.UUID, account_id: uuid.UUID
) -> SocialAccount:
    account = await session.scalar(
        select(SocialAccount)
        .where(SocialAccount.id == account_id, SocialAccount.workspace_id == workspace_id)
        .options(selectinload(SocialAccount.token), selectinload(SocialAccount.targets))
    )
    if account is None:
        raise NotFoundError("Account not found")
    return account


async def connect_mock(
    session: AsyncSession,
    *,
    platform: Platform,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    seed: str | None = None,
) -> SocialAccount:
    if not registry.uses_mock(platform):
        raise ConflictError(
            f"{platform.value} has live credentials configured, use the real OAuth flow"
        )
    state = await begin_connect(platform=platform, workspace_id=workspace_id, user_id=user_id)
    nonce = state.rsplit("state=", 1)[-1].split("&", 1)[0]
    return await complete_connect(session, state=nonce, code=seed or f"seed-{platform.value}")
