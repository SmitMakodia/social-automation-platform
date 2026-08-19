from __future__ import annotations

import uuid

from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse, RedirectResponse

from app.api.deps import DbSession, Workspace_
from app.core.config import settings
from app.core.errors import ValidationError
from app.core.rbac import Permission
from app.models.connections import SocialAccount
from app.models.enums import Platform
from app.platforms import registry
from app.platforms.base import PlatformError
from app.platforms.capabilities import manifest_for
from app.schemas.accounts import (
    AccountHealthOut,
    AccountOut,
    CapabilityOut,
    ConnectStartResponse,
    ConversationLimits,
    MediaLimits,
    PlatformTargetOut,
    QuotaOut,
    TextLimits,
)
from app.schemas.common import OkResponse
from app.services import accounts as account_service
from app.services import tokens as token_service

router = APIRouter(prefix="/accounts", tags=["accounts"])


def _to_out(account: SocialAccount) -> AccountOut:
    return AccountOut(
        id=account.id,
        platform=account.platform,
        external_id=account.external_id,
        handle=account.handle,
        display_name=account.display_name,
        avatar_url=account.avatar_url,
        profile_url=account.profile_url,
        health=account.health,
        health_detail=account.health_detail,
        is_mock=account.is_mock,
        is_enabled=account.is_enabled,
        granted_scopes=list(account.granted_scopes or []),
        missing_scopes=list(account.missing_scopes or []),
        last_validated_at=account.last_validated_at,
        last_metrics_sync_at=account.last_metrics_sync_at,
        created_at=account.created_at,
        token_state=token_service.expiry_state(account.token),
        token_expires_at=account.token.expires_at if account.token else None,
        targets=[PlatformTargetOut.model_validate(t) for t in account.targets],
    )


@router.get("/capabilities", response_model=list[CapabilityOut])
async def capabilities(context: Workspace_) -> list[CapabilityOut]:
    context.require(Permission.ACCOUNT_READ)
    statuses = {entry.platform: entry for entry in registry.status()}
    result: list[CapabilityOut] = []

    for platform in Platform:
        m = manifest_for(platform)
        status = statuses[platform]
        result.append(
            CapabilityOut(
                platform=platform,
                label=m.label,
                color_slot=m.color_slot,
                scopes=list(m.scopes),
                text=TextLimits(
                    max_chars=m.text.max_chars,
                    hashtag_limit=m.text.hashtag_limit,
                    mention_limit=m.text.mention_limit,
                    links_clickable=m.text.links_clickable,
                    link_counts_as_chars=m.text.link_counts_as_chars,
                    title_required=m.text.title_required,
                    title_max_chars=m.text.title_max_chars,
                ),
                media=MediaLimits(
                    required=m.media.required,
                    allows_text_only=m.media.allows_text_only,
                    max_count=m.media.max_count,
                    requires_public_url=m.media.requires_public_url,
                    carousel_min=m.media.carousel_min,
                    carousel_max=m.media.carousel_max,
                    carousel_mixed=m.media.carousel_mixed,
                    image_formats=list(m.media.image.formats) if m.media.image else [],
                    image_max_bytes=m.media.image.max_bytes if m.media.image else 0,
                    video_formats=list(m.media.video.formats) if m.media.video else [],
                    video_max_bytes=m.media.video.max_bytes if m.media.video else 0,
                    video_duration_min_s=m.media.video.duration_min_s if m.media.video else 0,
                    video_duration_max_s=m.media.video.duration_max_s if m.media.video else 0,
                ),
                conversations=ConversationLimits(
                    comments=m.conversations.comments,
                    dm=m.conversations.dm,
                    mentions=m.conversations.mentions,
                    dm_window_hours=m.conversations.dm_window_hours,
                    private_reply=m.conversations.private_reply,
                    can_hide_comments=m.conversations.can_hide_comments,
                    can_delete_comments=m.conversations.can_delete_comments,
                    can_like_comments=m.conversations.can_like_comments,
                    human_only_outside_window=m.conversations.human_only_outside_window,
                ),
                variants=list(m.publish.variants),
                requires_target=m.publish.requires_target,
                target_kind=m.publish.target_kind,
                supports_native_schedule=m.publish.supports_native_schedule,
                cost_model=m.cost.model,
                cost_per_post_usd=m.cost.per_post_usd,
                cost_per_link_post_usd=m.cost.per_link_post_usd,
                options=m.option_schema,
                notes=list(m.notes),
                configured=status.configured,
                using_mock=status.using_mock,
                missing_env=list(status.missing_env),
            )
        )
    return result


@router.get("", response_model=list[AccountOut])
async def list_accounts(session: DbSession, context: Workspace_) -> list[AccountOut]:
    context.require(Permission.ACCOUNT_READ)
    rows = await account_service.list_accounts(session, context.workspace_id)
    return [_to_out(account) for account in rows]


@router.post("/connect/{platform}", response_model=ConnectStartResponse)
async def start_connect(
    platform: Platform, context: Workspace_
) -> ConnectStartResponse:
    context.require(Permission.ACCOUNT_MANAGE)
    url = await account_service.begin_connect(
        platform=platform, workspace_id=context.workspace_id, user_id=context.user.id
    )
    return ConnectStartResponse(
        authorize_url=url, platform=platform, using_mock=registry.uses_mock(platform)
    )


@router.get("/{account_id}", response_model=AccountOut)
async def read_account(
    account_id: uuid.UUID, session: DbSession, context: Workspace_
) -> AccountOut:
    context.require(Permission.ACCOUNT_READ)
    account = await account_service.get_account(
        session, workspace_id=context.workspace_id, account_id=account_id
    )
    return _to_out(account)


@router.post("/{account_id}/health", response_model=AccountHealthOut)
async def check_health(
    account_id: uuid.UUID, session: DbSession, context: Workspace_
) -> AccountHealthOut:
    context.require(Permission.ACCOUNT_READ)
    account = await account_service.get_account(
        session, workspace_id=context.workspace_id, account_id=account_id
    )
    await account_service.refresh_health(session, account)

    quota_out: QuotaOut | None = None
    try:
        bundle = await token_service.usable_bundle(session, account)
        adapter = registry.adapter_for(account.platform)
        snapshot = await adapter.quota(bundle, account.external_id)
        quota_out = QuotaOut(
            bucket=snapshot.bucket,
            used=snapshot.used,
            quota=snapshot.quota,
            remaining=snapshot.remaining,
            resets_at=snapshot.resets_at,
            detail=snapshot.detail,
        )
    except PlatformError:
        quota_out = None

    await session.commit()
    return AccountHealthOut(
        account_id=account.id,
        health=account.health,
        detail=account.health_detail,
        granted_scopes=list(account.granted_scopes or []),
        missing_scopes=list(account.missing_scopes or []),
        token_state=token_service.expiry_state(account.token),
        quota=quota_out,
    )


@router.post("/{account_id}/targets/sync", response_model=list[PlatformTargetOut])
async def sync_targets(
    account_id: uuid.UUID, session: DbSession, context: Workspace_
) -> list[PlatformTargetOut]:
    context.require(Permission.ACCOUNT_MANAGE)
    account = await account_service.get_account(
        session, workspace_id=context.workspace_id, account_id=account_id
    )
    targets = await account_service.sync_targets(session, account)
    await session.commit()
    return [PlatformTargetOut.model_validate(t) for t in targets]


@router.patch("/{account_id}/enabled", response_model=AccountOut)
async def set_enabled(
    account_id: uuid.UUID, enabled: bool, session: DbSession, context: Workspace_
) -> AccountOut:
    context.require(Permission.ACCOUNT_MANAGE)
    account = await account_service.get_account(
        session, workspace_id=context.workspace_id, account_id=account_id
    )
    account.is_enabled = enabled
    await session.commit()
    return _to_out(account)


@router.delete("/{account_id}", response_model=OkResponse)
async def disconnect(
    account_id: uuid.UUID,
    session: DbSession,
    context: Workspace_,
    purge: bool = Query(default=False),
) -> OkResponse:
    context.require(Permission.ACCOUNT_MANAGE)
    account = await account_service.get_account(
        session, workspace_id=context.workspace_id, account_id=account_id
    )
    await account_service.disconnect(
        session, account=account, actor_id=context.user.id, purge=purge
    )
    await session.commit()
    return OkResponse()


@router.post("/mock/{platform}", response_model=AccountOut)
async def connect_mock(
    platform: Platform, session: DbSession, context: Workspace_, seed: str | None = None
) -> AccountOut:
    context.require(Permission.ACCOUNT_MANAGE)
    account = await account_service.connect_mock(
        session,
        platform=platform,
        workspace_id=context.workspace_id,
        user_id=context.user.id,
        seed=seed,
    )
    await session.commit()
    reloaded = await account_service.get_account(
        session, workspace_id=context.workspace_id, account_id=account.id
    )
    return _to_out(reloaded)


oauth_router = APIRouter(prefix="/oauth", tags=["oauth"])


@oauth_router.get("/{platform}/mock-consent", response_class=HTMLResponse)
async def mock_consent(platform: Platform, state: str) -> HTMLResponse:
    if not registry.uses_mock(platform):
        raise ValidationError("This platform has live credentials, the mock consent page is off")
    label = manifest_for(platform).label
    callback = f"{settings.app_base_url}/api/v1/oauth/{platform.value}/callback"
    return HTMLResponse(
        f"""<!doctype html><html><head><meta charset="utf-8">
<title>Simulated {label} consent</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{{color-scheme:light dark}}
body{{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;background:#f4efe7;color:#1a1613;
display:grid;place-items:center;min-height:100dvh;margin:0;padding:24px}}
main{{background:#faf7f2;border:1px solid rgba(26,22,19,.1);border-radius:12px;padding:28px;max-width:420px}}
h1{{font-size:18px;margin:0 0 8px}}
p{{color:#5c534a;font-size:14px;line-height:1.55;margin:0 0 20px}}
a{{display:inline-block;background:#17603a;color:#fff;text-decoration:none;padding:10px 18px;
border-radius:999px;font-size:14px;font-weight:600}}
code{{background:#ede5d9;padding:2px 6px;border-radius:4px;font-size:12px}}
@media(prefers-color-scheme:dark){{body{{background:#12100e;color:#f7f3ec}}
main{{background:#1b1815;border-color:rgba(247,243,236,.1)}}p{{color:#c4b8a8}}
code{{background:#2b2621}}a{{background:#3f9c69;color:#0d1f16}}}}
</style></head><body><main>
<h1>Simulated {label} consent</h1>
<p>No live {label} credentials are configured, so this stands in for the real consent screen.
Approving connects a simulated account with the full scope set from the capability manifest.
Set <code>{platform.value.upper()}</code> credentials in <code>.env</code> to use the real flow.</p>
<a href="{callback}?state={state}&amp;code=mock-authorization-code">Approve connection</a>
</main></body></html>"""
    )


@oauth_router.get("/{platform}/callback")
async def oauth_callback(
    platform: Platform,
    session: DbSession,
    state: str = "",
    code: str = "",
    error: str = "",
) -> RedirectResponse:
    base = settings.frontend_base_url.rstrip("/")
    if error:
        return RedirectResponse(f"{base}/accounts?error={error}", status_code=303)
    if not state or not code:
        return RedirectResponse(f"{base}/accounts?error=missing_state_or_code", status_code=303)

    try:
        account = await account_service.complete_connect(session, state=state, code=code)
        await session.commit()
    except (ValidationError, PlatformError) as exc:
        await session.rollback()
        message = getattr(exc, "message", str(exc))
        return RedirectResponse(f"{base}/accounts?error={message[:120]}", status_code=303)

    return RedirectResponse(f"{base}/accounts?connected={account.platform.value}", status_code=303)
