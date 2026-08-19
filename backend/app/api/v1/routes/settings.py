from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import DbSession, Workspace_
from app.core import timezones
from app.core.config import settings as app_settings
from app.core.encryption import get_cipher, mask_secret, secret_fingerprint
from app.core.errors import StaleVersionError
from app.core.rbac import Permission
from app.models.enums import Platform
from app.models.operations import Setting
from app.platforms import registry
from app.schemas.common import OkResponse
from app.services import audit

router = APIRouter(prefix="/settings", tags=["settings"])

SECRET_KEYS = frozenset(
    {
        "smtp_password",
        "webhook_secret",
        "custom_api_key",
    }
)


class SettingWrite(BaseModel):
    key: str = Field(min_length=1, max_length=120)
    value: Any = None
    version: int = Field(default=1, ge=1)
    is_secret: bool = False


class BulkSettingWrite(BaseModel):
    items: list[SettingWrite] = Field(min_length=1, max_length=100)


def _read_value(record: Setting) -> Any:
    if record.is_secret:
        return {"masked": True, "fingerprint": record.secret_fingerprint}
    return record.value.get("value") if isinstance(record.value, dict) else record.value


@router.get("/timezones")
async def list_timezones(context: Workspace_) -> dict[str, Any]:
    context.require(Permission.SETTINGS_READ)
    return {
        "current": timezones.describe(context.workspace.timezone),
        "summary": timezones.summary(),
        "zones": timezones.catalogue(),
    }


@router.get("")
async def read_settings(session: DbSession, context: Workspace_) -> dict[str, Any]:
    context.require(Permission.SETTINGS_READ)
    rows = (
        await session.scalars(
            select(Setting).where(Setting.workspace_id == context.workspace_id)
        )
    ).all()

    return {
        "workspace": {
            "name": context.workspace.name,
            "slug": context.workspace.slug,
            "timezone": context.workspace.timezone,
            "timezone_detail": timezones.describe(context.workspace.timezone),
            "approval_required": context.workspace.approval_required,
            "brand_voice": context.workspace.brand_voice,
        },
        "values": {
            row.key: {
                "value": _read_value(row),
                "version": row.version,
                "is_secret": row.is_secret,
                "updated_at": row.updated_at.isoformat(),
            }
            for row in rows
        },
        "environment": {
            "app_env": app_settings.app_env,
            "mock_platforms": app_settings.enable_mock_platforms,
            "ai_provider": app_settings.ai_provider,
            "ai_enabled": app_settings.ai_enabled,
            "media_public_base_url": app_settings.media_public_base_url,
            "linkedin_api_version": app_settings.linkedin_api_version,
            "tiktok_client_audited": app_settings.tiktok_client_audited,
        },
    }


@router.get("/platforms")
async def platform_setup(context: Workspace_) -> list[dict[str, Any]]:
    context.require(Permission.SETTINGS_READ)
    statuses = {entry.platform: entry for entry in registry.status()}

    field_map: dict[Platform, list[dict[str, Any]]] = {
        Platform.FACEBOOK: [
            {"env": "FACEBOOK_APP_ID", "label": "App ID", "secret": False},
            {"env": "FACEBOOK_APP_SECRET", "label": "App secret", "secret": True},
            {"env": "FACEBOOK_GRAPH_VERSION", "label": "Graph API version", "secret": False},
        ],
        Platform.INSTAGRAM: [
            {"env": "INSTAGRAM_APP_ID", "label": "App ID", "secret": False},
            {"env": "INSTAGRAM_APP_SECRET", "label": "App secret", "secret": True},
        ],
        Platform.THREADS: [
            {"env": "THREADS_APP_ID", "label": "App ID", "secret": False},
            {"env": "THREADS_APP_SECRET", "label": "App secret", "secret": True},
        ],
        Platform.LINKEDIN: [
            {"env": "LINKEDIN_CLIENT_ID", "label": "Client ID", "secret": False},
            {"env": "LINKEDIN_CLIENT_SECRET", "label": "Client secret", "secret": True},
            {
                "env": "LINKEDIN_API_VERSION",
                "label": "LinkedIn-Version header",
                "secret": False,
                "help": "YYYYMM. Requests without it return 400 and versions sunset yearly.",
            },
        ],
        Platform.X: [
            {"env": "X_CLIENT_ID", "label": "Client ID", "secret": False},
            {"env": "X_CLIENT_SECRET", "label": "Client secret", "secret": True},
            {
                "env": "X_MONTHLY_BUDGET_USD",
                "label": "Monthly budget in USD",
                "secret": False,
                "help": "Posting is pay per use. A post with a link costs about 0.20 USD.",
            },
        ],
        Platform.YOUTUBE: [
            {"env": "YOUTUBE_CLIENT_ID", "label": "OAuth client ID", "secret": False},
            {"env": "YOUTUBE_CLIENT_SECRET", "label": "OAuth client secret", "secret": True},
            {
                "env": "YOUTUBE_DAILY_QUOTA_UNITS",
                "label": "Daily quota units",
                "secret": False,
                "help": "Default project ceiling is 10000 units per day.",
            },
        ],
        Platform.TIKTOK: [
            {"env": "TIKTOK_CLIENT_KEY", "label": "Client key", "secret": False},
            {"env": "TIKTOK_CLIENT_SECRET", "label": "Client secret", "secret": True},
            {
                "env": "TIKTOK_CLIENT_AUDITED",
                "label": "Audit passed",
                "secret": False,
                "help": "Until the audit passes every post is forced to SELF_ONLY.",
            },
        ],
        Platform.PINTEREST: [
            {"env": "PINTEREST_APP_ID", "label": "App ID", "secret": False},
            {"env": "PINTEREST_APP_SECRET", "label": "App secret", "secret": True},
        ],
        Platform.REDDIT: [
            {"env": "REDDIT_CLIENT_ID", "label": "Client ID", "secret": False},
            {"env": "REDDIT_CLIENT_SECRET", "label": "Client secret", "secret": True},
            {
                "env": "REDDIT_USER_AGENT",
                "label": "User agent",
                "secret": False,
                "help": "Must be descriptive and name a contact, or Reddit blocks the app.",
            },
        ],
    }

    result = []
    for platform in Platform:
        credentials = app_settings.platform_credentials(platform.value)
        status = statuses[platform]
        manifest = registry.manifest(platform)
        fields = []
        for field in field_map[platform]:
            raw = getattr(app_settings, field["env"].lower(), "")
            fields.append(
                {
                    **field,
                    "configured": bool(raw),
                    "preview": mask_secret(str(raw)) if field["secret"] else str(raw),
                }
            )
        result.append(
            {
                "platform": platform.value,
                "label": manifest.label,
                "color_slot": manifest.color_slot,
                "configured": status.configured,
                "using_mock": status.using_mock,
                "redirect_uri": app_settings.redirect_uri(credentials.redirect_path),
                "scopes": list(manifest.scopes),
                "notes": list(manifest.notes),
                "fields": fields,
            }
        )
    return result


@router.put("", response_model=dict)
async def write_settings(
    payload: BulkSettingWrite, session: DbSession, context: Workspace_
) -> dict[str, Any]:
    context.require(Permission.SETTINGS_MANAGE)
    cipher = get_cipher()
    saved: dict[str, Any] = {}

    for item in payload.items:
        record = await session.scalar(
            select(Setting).where(
                Setting.workspace_id == context.workspace_id, Setting.key == item.key
            )
        )
        is_secret = item.is_secret or item.key in SECRET_KEYS

        if record is None:
            record = Setting(
                workspace_id=context.workspace_id, key=item.key, value={}, version=0
            )
            session.add(record)
        elif record.version != item.version:
            raise StaleVersionError(
                f"Setting {item.key} was changed elsewhere",
                details={"key": item.key, "actual_version": record.version},
            )

        if is_secret and item.value:
            record.value = {
                "cipher": cipher.encrypt(
                    str(item.value), aad=f"setting:{context.workspace_id}:{item.key}"
                )
            }
            record.secret_fingerprint = secret_fingerprint(str(item.value))
        elif not is_secret:
            record.value = {"value": item.value}

        record.is_secret = is_secret
        record.version += 1
        record.updated_by_id = context.user.id
        saved[item.key] = {"version": record.version, "is_secret": is_secret}

    await audit.record(
        session,
        action="settings.updated",
        entity_type="settings",
        workspace_id=context.workspace_id,
        actor_id=context.user.id,
        actor_label=context.user.email,
        changes={"keys": sorted(saved)},
    )
    await session.commit()
    return {"saved": saved}


@router.delete("/{key}", response_model=OkResponse)
async def delete_setting(key: str, session: DbSession, context: Workspace_) -> OkResponse:
    context.require(Permission.SETTINGS_MANAGE)
    record = await session.scalar(
        select(Setting).where(
            Setting.workspace_id == context.workspace_id, Setting.key == key
        )
    )
    if record is not None:
        await session.delete(record)
        await session.commit()
    return OkResponse()
