from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from app.core.config import PlatformCredentials, settings
from app.models.enums import AccountHealth, ErrorClass, Platform
from app.platforms.base import (
    AccountHealthReport,
    AccountMetricSample,
    AccountProfile,
    ConversationPage,
    MetricSample,
    PlatformError,
    PublishJob,
    PublishResult,
    PublishTarget,
    QuotaSnapshot,
    SendResult,
    TokenBundle,
)
from app.platforms.capabilities import manifest_for
from app.platforms.http import PlatformHttp


@dataclass(frozen=True, slots=True)
class OAuthSpec:
    authorize_url: str
    token_url: str
    scope_separator: str = " "
    uses_pkce: bool = False
    client_auth: str = "body"
    extra_authorize_params: tuple[tuple[str, str], ...] = ()
    refresh_grant: str = "refresh_token"


def _expires_at(payload: dict[str, Any], key: str = "expires_in") -> datetime | None:
    raw = payload.get(key)
    if raw is None:
        return None
    try:
        seconds = int(float(raw))
    except (TypeError, ValueError):
        return None
    return datetime.now(UTC) + timedelta(seconds=seconds)


def _scopes(payload: dict[str, Any], fallback: list[str], separator: str = " ") -> list[str]:
    granted = payload.get("scope") or payload.get("scopes")
    if isinstance(granted, list):
        return [str(item) for item in granted]
    if isinstance(granted, str) and granted.strip():
        cleaned = granted.replace(",", separator) if separator != "," else granted
        return [item for item in cleaned.split(separator) if item]
    return list(fallback)


class LiveAdapter:
    platform: Platform
    oauth: OAuthSpec
    api_base: str = ""

    def __init__(self) -> None:
        self.manifest = manifest_for(self.platform)
        self.http = PlatformHttp(
            self.platform.value,
            base_url=self.api_base,
            default_headers=self.static_headers(),
        )

    @property
    def credentials(self) -> PlatformCredentials:
        return settings.platform_credentials(self.platform.value)

    @property
    def redirect_uri(self) -> str:
        return settings.redirect_uri(self.credentials.redirect_path)

    def static_headers(self) -> dict[str, str]:
        return {}

    def require_credentials(self) -> PlatformCredentials:
        credentials = self.credentials
        if not credentials.configured:
            raise PlatformError(
                f"{self.manifest.label} has no client id or secret configured",
                error_class=ErrorClass.PERMISSION_DENIED,
                code="not_configured",
            )
        return credentials

    def authorize_url(self, *, state: str, code_challenge: str | None = None) -> str:
        credentials = self.require_credentials()
        params: dict[str, str] = {
            "client_id": credentials.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "state": state,
            "scope": self.oauth.scope_separator.join(self.manifest.scopes),
        }
        params.update(dict(self.oauth.extra_authorize_params))

        if self.oauth.uses_pkce:
            if not code_challenge:
                raise PlatformError(
                    f"{self.manifest.label} requires PKCE and no code challenge was supplied",
                    error_class=ErrorClass.VALIDATION_FAILED,
                    code="pkce_required",
                )
            params["code_challenge"] = code_challenge
            params["code_challenge_method"] = "S256"

        return f"{self.oauth.authorize_url}?{urlencode(params)}"

    def _client_auth(self) -> tuple[dict[str, str], tuple[str, str] | None]:
        credentials = self.require_credentials()
        if self.oauth.client_auth == "basic":
            raw = f"{credentials.client_id}:{credentials.client_secret}".encode()
            encoded = base64.b64encode(raw).decode()
            return {"authorization": f"Basic {encoded}"}, None
        return {}, None

    def _token_form(self, **fields: str) -> dict[str, str]:
        credentials = self.require_credentials()
        form = {key: value for key, value in fields.items() if value}
        if self.oauth.client_auth == "body":
            form["client_id"] = credentials.client_id
            form["client_secret"] = credentials.client_secret
        elif self.oauth.client_auth == "basic":
            form["client_id"] = credentials.client_id
        return form

    async def token_request(self, form: dict[str, str]) -> dict[str, Any]:
        headers, auth = self._client_auth()
        headers["content-type"] = "application/x-www-form-urlencoded"
        return await self.http.request(
            "POST",
            self.oauth.token_url,
            data=form,
            headers=headers,
            auth=auth,
            attempts=2,
        )

    async def exchange_code(
        self, *, code: str, code_verifier: str | None = None
    ) -> tuple[TokenBundle, AccountProfile]:
        form = self._token_form(
            grant_type="authorization_code",
            code=code,
            redirect_uri=self.redirect_uri,
            code_verifier=code_verifier or "",
        )
        payload = await self.token_request(form)
        token = self.token_from_payload(payload)
        profile = await self.fetch_profile(token)
        return token, profile

    def token_from_payload(
        self, payload: dict[str, Any], *, previous: TokenBundle | None = None
    ) -> TokenBundle:
        access = payload.get("access_token")
        if not access:
            raise PlatformError(
                f"{self.manifest.label} returned no access token",
                error_class=ErrorClass.AUTH_EXPIRED,
                code="no_access_token",
                response=payload,
            )
        return TokenBundle(
            access_token=str(access),
            refresh_token=payload.get("refresh_token")
            or (previous.refresh_token if previous else None),
            token_type=str(payload.get("token_type") or "bearer"),
            expires_at=_expires_at(payload),
            refresh_expires_at=_expires_at(payload, "refresh_token_expires_in"),
            scopes=_scopes(
                payload,
                list(previous.scopes) if previous else list(self.manifest.scopes),
                self.oauth.scope_separator,
            ),
            extra={
                key: value
                for key, value in payload.items()
                if key
                not in {"access_token", "refresh_token", "expires_in", "scope", "token_type"}
            },
        )

    async def refresh(self, token: TokenBundle) -> TokenBundle:
        if not token.refresh_token:
            raise PlatformError(
                f"{self.manifest.label} issued no refresh token, the user must reconnect",
                error_class=ErrorClass.AUTH_EXPIRED,
                code="no_refresh_token",
            )
        form = self._token_form(
            grant_type=self.oauth.refresh_grant,
            refresh_token=token.refresh_token,
        )
        payload = await self.token_request(form)
        return self.token_from_payload(payload, previous=token)

    async def validate(self, token: TokenBundle) -> AccountHealthReport:
        required = set(self.manifest.scopes)
        granted = set(token.scopes or [])
        missing = sorted(required - granted) if granted else []

        try:
            await self.fetch_profile(token)
        except PlatformError as exc:
            if exc.error_class is ErrorClass.AUTH_EXPIRED:
                return AccountHealthReport(
                    health=AccountHealth.NEEDS_RECONNECT,
                    detail=exc.message,
                    granted_scopes=sorted(granted),
                    missing_scopes=missing,
                )
            return AccountHealthReport(
                health=AccountHealth.DEGRADED,
                detail=exc.message,
                granted_scopes=sorted(granted),
                missing_scopes=missing,
            )

        if missing:
            return AccountHealthReport(
                health=AccountHealth.DEGRADED,
                detail=f"Missing {', '.join(missing)}. Reconnect and grant every scope.",
                granted_scopes=sorted(granted),
                missing_scopes=missing,
            )

        return AccountHealthReport(
            health=AccountHealth.HEALTHY,
            detail=None,
            granted_scopes=sorted(granted) or list(self.manifest.scopes),
            missing_scopes=[],
        )

    async def fetch_profile(self, token: TokenBundle) -> AccountProfile:
        raise NotImplementedError

    async def list_targets(self, token: TokenBundle) -> list[PublishTarget]:
        return []

    async def quota(self, token: TokenBundle, account_external_id: str) -> QuotaSnapshot:
        return QuotaSnapshot(
            bucket="daily_publish",
            used=0,
            quota=self.manifest.limits.daily_publish,
            resets_at=_midnight_utc(),
            detail={"source": "manifest_fallback"},
        )

    async def publish(self, token: TokenBundle, job: PublishJob) -> PublishResult:
        raise NotImplementedError

    async def fetch_post_metrics(self, token: TokenBundle, external_post_id: str) -> MetricSample:
        return MetricSample(captured_at=datetime.now(UTC))

    async def fetch_account_metrics(
        self, token: TokenBundle, account_external_id: str
    ) -> AccountMetricSample:
        return AccountMetricSample(captured_at=datetime.now(UTC))

    async def fetch_conversations(
        self, token: TokenBundle, account_external_id: str, cursor: str | None = None
    ) -> ConversationPage:
        return ConversationPage(threads=[])

    async def send_reply(
        self,
        token: TokenBundle,
        *,
        thread: Any,
        body: str,
        mode: str = "reply",
    ) -> SendResult:
        raise PlatformError(
            f"{self.manifest.label} has no reply API wired",
            error_class=ErrorClass.VALIDATION_FAILED,
            code="reply_unsupported",
        )

    async def moderate(
        self, token: TokenBundle, *, external_comment_id: str, action: str
    ) -> None:
        allowed = {
            "hide": self.manifest.conversations.can_hide_comments,
            "unhide": self.manifest.conversations.can_hide_comments,
            "delete": self.manifest.conversations.can_delete_comments,
            "like": self.manifest.conversations.can_like_comments,
        }
        if not allowed.get(action, False):
            raise PlatformError(
                f"{self.manifest.label} does not support the {action} action",
                error_class=ErrorClass.VALIDATION_FAILED,
                code="moderation_unsupported",
            )
        await self.apply_moderation(token, external_comment_id=external_comment_id, action=action)

    async def apply_moderation(
        self, token: TokenBundle, *, external_comment_id: str, action: str
    ) -> None:
        raise PlatformError(
            f"{self.manifest.label} moderation is not wired",
            error_class=ErrorClass.VALIDATION_FAILED,
            code="moderation_unsupported",
        )

    def require_media(self, job: PublishJob) -> None:
        if self.manifest.media.required and not job.media:
            raise PlatformError(
                f"{self.manifest.label} requires at least one image or video",
                error_class=ErrorClass.VALIDATION_FAILED,
                code="media_required",
            )

    def require_public_urls(self, job: PublishJob) -> None:
        if not self.manifest.media.requires_public_url:
            return
        for item in job.media:
            if not item.public_url or not item.public_url.startswith("https://"):
                raise PlatformError(
                    f"{self.manifest.label} fetches media itself and needs a public HTTPS URL",
                    error_class=ErrorClass.VALIDATION_FAILED,
                    code="public_url_required",
                )

    def require_option(self, job: PublishJob, key: str) -> Any:
        value = job.options.get(key)
        if key not in job.options or value is None or value == "":
            raise PlatformError(
                f"{self.manifest.label} requires the {key.replace('_', ' ')} option",
                error_class=ErrorClass.VALIDATION_FAILED,
                code=f"missing_{key}",
            )
        return value

    def require_target(self, job: PublishJob) -> str:
        if not self.manifest.publish.requires_target:
            return job.publish_target_id or ""
        if not job.publish_target_id:
            raise PlatformError(
                f"{self.manifest.label} needs a {self.manifest.publish.target_kind} to post to",
                error_class=ErrorClass.VALIDATION_FAILED,
                code="target_required",
            )
        return job.publish_target_id


async def read_asset_bytes(http: PlatformHttp, item: Any) -> bytes:
    local_path = getattr(item, "local_path", None)
    if local_path:
        from pathlib import Path

        path = Path(local_path)
        if await asyncio.to_thread(path.exists):
            return await asyncio.to_thread(path.read_bytes)

    public_url = getattr(item, "public_url", None)
    if public_url:
        return await http.fetch_bytes(str(public_url))

    raise PlatformError(
        "The asset has neither a readable local path nor a public URL to upload from",
        error_class=ErrorClass.VALIDATION_FAILED,
        code="asset_unreadable",
    )


def _midnight_utc() -> datetime:
    now = datetime.now(UTC)
    return (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
