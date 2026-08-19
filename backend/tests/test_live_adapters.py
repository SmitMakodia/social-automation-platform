from __future__ import annotations

import uuid
from importlib import import_module
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.core.config import settings
from app.models.enums import ErrorClass, Platform
from app.platforms import registry
from app.platforms.base import (
    MediaRef,
    PlatformAdapter,
    PlatformError,
    PublishJob,
    TokenBundle,
)
from app.platforms.capabilities import manifest_for
from app.platforms.http import PlatformHttp, classify_status, parse_retry_after, redact

ALL_PLATFORMS = list(Platform)

PKCE_PLATFORMS = {Platform.X, Platform.TIKTOK}


def live_adapter(platform: Platform) -> Any:
    module_path, class_name = registry._LIVE_BUILDERS[platform].split(":")
    return getattr(import_module(module_path), class_name)()


@pytest.fixture(autouse=True)
def _credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    for field in (
        "facebook_app_id",
        "instagram_app_id",
        "threads_app_id",
        "linkedin_client_id",
        "x_client_id",
        "youtube_client_id",
        "tiktok_client_key",
        "pinterest_app_id",
        "reddit_client_id",
    ):
        monkeypatch.setattr(settings, field, "test-client-id", raising=False)
    for field in (
        "facebook_app_secret",
        "instagram_app_secret",
        "threads_app_secret",
        "linkedin_client_secret",
        "x_client_secret",
        "youtube_client_secret",
        "tiktok_client_secret",
        "pinterest_app_secret",
        "reddit_client_secret",
    ):
        monkeypatch.setattr(settings, field, "test-client-secret", raising=False)


@pytest.mark.parametrize("platform", ALL_PLATFORMS, ids=lambda p: p.value)
def test_live_adapter_satisfies_the_same_protocol_as_the_mock(platform: Platform) -> None:
    adapter = live_adapter(platform)
    assert isinstance(adapter, PlatformAdapter)
    assert adapter.platform is platform


@pytest.mark.parametrize("platform", ALL_PLATFORMS, ids=lambda p: p.value)
def test_authorize_url_carries_state_scopes_and_redirect(platform: Platform) -> None:
    adapter = live_adapter(platform)
    challenge = "a" * 43 if platform in PKCE_PLATFORMS else None

    url = adapter.authorize_url(state="state-token", code_challenge=challenge)
    parsed = urlparse(url)
    query = parse_qs(parsed.query)

    assert parsed.scheme == "https", f"{platform.value} must send users to an https consent screen"
    assert query["state"] == ["state-token"]
    assert query["redirect_uri"] == [adapter.redirect_uri]
    assert query["response_type"] == ["code"]

    manifest = manifest_for(platform)
    granted = query["scope"][0]
    for scope in manifest.scopes:
        assert scope in granted, f"{platform.value} authorize URL is missing {scope}"


@pytest.mark.parametrize("platform", sorted(PKCE_PLATFORMS, key=lambda p: p.value))
def test_pkce_platforms_refuse_to_build_a_url_without_a_challenge(platform: Platform) -> None:
    adapter = live_adapter(platform)
    with pytest.raises(PlatformError) as exc:
        adapter.authorize_url(state="state-token")
    assert exc.value.code == "pkce_required"

    url = adapter.authorize_url(state="state-token", code_challenge="b" * 43)
    query = parse_qs(urlparse(url).query)
    assert query["code_challenge_method"] == ["S256"]


@pytest.mark.parametrize("platform", ALL_PLATFORMS, ids=lambda p: p.value)
def test_missing_credentials_are_refused_before_any_network_call(
    platform: Platform, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = [platform.value]
    if platform is Platform.INSTAGRAM:
        names.append("facebook")

    for name in names:
        for suffix in ("app_id", "client_id", "client_key", "app_secret", "client_secret"):
            field = f"{name}_{suffix}"
            if hasattr(settings, field):
                monkeypatch.setattr(settings, field, "", raising=False)

    adapter = live_adapter(platform)
    with pytest.raises(PlatformError) as exc:
        adapter.authorize_url(state="s", code_challenge="c" * 43)
    assert exc.value.code == "not_configured"
    assert exc.value.error_class is ErrorClass.PERMISSION_DENIED


REFRESH_TOKEN_PLATFORMS = [
    Platform.LINKEDIN,
    Platform.X,
    Platform.YOUTUBE,
    Platform.TIKTOK,
    Platform.PINTEREST,
    Platform.REDDIT,
]


@pytest.mark.parametrize("platform", REFRESH_TOKEN_PLATFORMS, ids=lambda p: p.value)
async def test_refresh_without_a_refresh_token_asks_for_reconnect(platform: Platform) -> None:
    adapter = live_adapter(platform)
    with pytest.raises(PlatformError) as exc:
        await adapter.refresh(TokenBundle(access_token="stale"))
    assert exc.value.error_class is ErrorClass.AUTH_EXPIRED


@pytest.mark.parametrize("platform", ALL_PLATFORMS, ids=lambda p: p.value)
async def test_moderation_matches_the_manifest_exactly_like_the_mock(platform: Platform) -> None:
    adapter = live_adapter(platform)
    manifest = manifest_for(platform)
    token = TokenBundle(access_token="t")

    if manifest.conversations.can_hide_comments:
        return

    with pytest.raises(PlatformError) as exc:
        await adapter.moderate(token, external_comment_id="c1", action="hide")
    assert exc.value.error_class is ErrorClass.VALIDATION_FAILED


async def test_media_required_platforms_reject_a_text_only_job() -> None:
    for platform in (Platform.INSTAGRAM, Platform.TIKTOK, Platform.YOUTUBE, Platform.PINTEREST):
        adapter = live_adapter(platform)
        job = PublishJob(
            target_id=uuid.uuid4(),
            workspace_id=uuid.uuid4(),
            platform=platform,
            account_external_id="acct",
            body="No media attached",
            publish_target_id="board-or-target",
            options={"privacy_level": "SELF_ONLY", "made_for_kids": False},
        )
        with pytest.raises(PlatformError) as exc:
            await adapter.publish(TokenBundle(access_token="t"), job)
        assert exc.value.error_class is ErrorClass.VALIDATION_FAILED
        assert exc.value.code in {"media_required", "video_required"}


async def test_instagram_refuses_media_without_a_public_https_url() -> None:
    adapter = live_adapter(Platform.INSTAGRAM)
    job = PublishJob(
        target_id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        platform=Platform.INSTAGRAM,
        account_external_id="acct",
        body="A caption",
        media=[
            MediaRef(
                asset_id=uuid.uuid4(),
                kind="image",
                mime_type="image/jpeg",
                public_url=None,
                local_path="/tmp/only-local.jpg",
                byte_size=1024,
            )
        ],
    )
    with pytest.raises(PlatformError) as exc:
        await adapter.publish(TokenBundle(access_token="t"), job)
    assert exc.value.code == "public_url_required"


async def test_youtube_requires_an_explicit_made_for_kids_declaration() -> None:
    adapter = live_adapter(Platform.YOUTUBE)
    job = PublishJob(
        target_id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        platform=Platform.YOUTUBE,
        account_external_id="channel",
        body="A video description",
        media=[
            MediaRef(
                asset_id=uuid.uuid4(),
                kind="video",
                mime_type="video/mp4",
                public_url="https://cdn.example.com/a.mp4",
                local_path=None,
                byte_size=2048,
            )
        ],
        options={"privacy_status": "private"},
    )
    with pytest.raises(PlatformError) as exc:
        await adapter.publish(TokenBundle(access_token="t"), job)
    assert exc.value.code == "missing_made_for_kids"


async def test_unaudited_tiktok_client_cannot_direct_post_publicly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "tiktok_client_audited", False, raising=False)
    adapter = live_adapter(Platform.TIKTOK)

    async def fake_creator_info(_token: TokenBundle) -> dict[str, Any]:
        return {"privacy_level_options": ["PUBLIC_TO_EVERYONE", "SELF_ONLY"]}

    monkeypatch.setattr(adapter, "creator_info", fake_creator_info)

    job = PublishJob(
        target_id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        platform=Platform.TIKTOK,
        account_external_id="open-id",
        body="A caption",
        media=[
            MediaRef(
                asset_id=uuid.uuid4(),
                kind="video",
                mime_type="video/mp4",
                public_url="https://cdn.example.com/a.mp4",
                local_path=None,
                byte_size=2048,
            )
        ],
        options={"privacy_level": "PUBLIC_TO_EVERYONE"},
        variant="direct_post",
    )

    with pytest.raises(PlatformError) as exc:
        await adapter.publish(TokenBundle(access_token="t"), job)
    assert exc.value.code == "audit_required"
    assert exc.value.error_class is ErrorClass.PERMISSION_DENIED


async def test_tiktok_refuses_a_privacy_level_the_creator_cannot_use(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "tiktok_client_audited", True, raising=False)
    adapter = live_adapter(Platform.TIKTOK)

    async def fake_creator_info(_token: TokenBundle) -> dict[str, Any]:
        return {"privacy_level_options": ["SELF_ONLY"]}

    monkeypatch.setattr(adapter, "creator_info", fake_creator_info)

    job = PublishJob(
        target_id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        platform=Platform.TIKTOK,
        account_external_id="open-id",
        body="A caption",
        media=[
            MediaRef(
                asset_id=uuid.uuid4(),
                kind="video",
                mime_type="video/mp4",
                public_url="https://cdn.example.com/a.mp4",
                local_path=None,
                byte_size=2048,
            )
        ],
        options={"privacy_level": "PUBLIC_TO_EVERYONE"},
    )

    with pytest.raises(PlatformError) as exc:
        await adapter.publish(TokenBundle(access_token="t"), job)
    assert exc.value.code == "privacy_level_not_allowed"


async def test_linkedin_sends_the_version_header_on_every_request() -> None:
    adapter = live_adapter(Platform.LINKEDIN)
    headers = adapter.http.default_headers
    assert headers["linkedin-version"] == settings.linkedin_api_version
    assert headers["x-restli-protocol-version"] == "2.0.0"


async def test_reddit_always_sends_a_descriptive_user_agent() -> None:
    adapter = live_adapter(Platform.REDDIT)
    agent = adapter.http.default_headers["user-agent"]
    assert agent and agent != "python-httpx"
    assert ":" in agent, "Reddit expects platform:app-id:version and blocks generic agents"


def test_meta_adapters_follow_the_configured_graph_version() -> None:
    for platform in (Platform.FACEBOOK, Platform.INSTAGRAM):
        adapter = live_adapter(platform)
        configured = settings.platform_credentials(platform.value).extra.get("graph_version")
        if configured:
            assert adapter.api_base.endswith(str(configured))
            assert adapter.http.base_url == adapter.api_base


def test_error_classification_maps_http_status_to_the_retry_taxonomy() -> None:
    assert classify_status(401) is ErrorClass.AUTH_EXPIRED
    assert classify_status(403) is ErrorClass.PERMISSION_DENIED
    assert classify_status(429) is ErrorClass.RATE_LIMITED
    assert classify_status(409) is ErrorClass.DUPLICATE_CONTENT
    assert classify_status(422) is ErrorClass.VALIDATION_FAILED
    assert classify_status(503) is ErrorClass.TRANSIENT

    assert PlatformError("x", error_class=classify_status(422)).is_terminal
    assert PlatformError("x", error_class=classify_status(429)).is_deferrable
    assert PlatformError("x", error_class=classify_status(401)).should_disconnect_account


def test_retry_after_is_read_from_every_header_variant() -> None:
    plain = httpx.Response(429, headers={"retry-after": "42"})
    assert parse_retry_after(plain) == 42

    discord_style = httpx.Response(429, headers={"x-ratelimit-reset-after": "17.5"})
    assert parse_retry_after(discord_style) == 17

    assert parse_retry_after(httpx.Response(500)) is None
    capped = httpx.Response(429, headers={"retry-after": "999999"})
    assert parse_retry_after(capped) == 24 * 3600


def test_meta_error_codes_survive_redaction_and_refine_the_status() -> None:
    adapter = live_adapter(Platform.FACEBOOK)

    live_shape = redact(
        {"error": {"code": 190, "error_subcode": 463, "message": "Session expired"}}
    )
    assert live_shape["error"]["code"] == 190, (
        "the numeric error code must survive redaction or classify_meta cannot read it"
    )
    assert adapter.classify_meta(live_shape, ErrorClass.VALIDATION_FAILED) is ErrorClass.AUTH_EXPIRED

    as_strings = {"error": {"code": "4", "message": "Application request limit reached"}}
    assert adapter.classify_meta(as_strings, ErrorClass.UNKNOWN) is ErrorClass.RATE_LIMITED

    expired = {"error": {"code": 190, "error_subcode": 463, "message": "Session expired"}}
    assert adapter.classify_meta(expired, ErrorClass.VALIDATION_FAILED) is ErrorClass.AUTH_EXPIRED

    throttled = {"error": {"code": 4, "message": "Application request limit reached"}}
    assert adapter.classify_meta(throttled, ErrorClass.VALIDATION_FAILED) is ErrorClass.RATE_LIMITED

    duplicate = {"error": {"code": 506, "message": "Duplicate status message"}}
    assert (
        adapter.classify_meta(duplicate, ErrorClass.VALIDATION_FAILED)
        is ErrorClass.DUPLICATE_CONTENT
    )

    unknown = {"error": {"code": 99999, "message": "Something new"}}
    assert adapter.classify_meta(unknown, ErrorClass.TRANSIENT) is ErrorClass.TRANSIENT


def test_secrets_never_reach_the_attempt_log() -> None:
    payload = {
        "access_token": "super-secret",
        "refresh_token": "also-secret",
        "nested": {"client_secret": "hidden", "id": "visible"},
        "list": [{"code": "secret-code"}],
        "message": "fine to keep",
    }
    cleaned = redact(payload)

    assert cleaned["access_token"] == "[redacted]"
    assert cleaned["refresh_token"] == "[redacted]"
    assert cleaned["nested"]["client_secret"] == "[redacted]"
    assert cleaned["nested"]["id"] == "visible"
    assert cleaned["list"][0]["code"] == "[redacted]"
    assert redact({"code": 190})["code"] == 190
    assert cleaned["message"] == "fine to keep"

    assert "super-secret" not in str(cleaned)


def test_long_values_are_truncated_so_one_response_cannot_flood_the_log() -> None:
    cleaned = redact({"body": "x" * 5000})
    assert len(cleaned["body"]) < 500


def test_error_description_prefers_the_platform_message() -> None:
    http = PlatformHttp("test")

    message, code = http.describe({"error": {"message": "Bad token", "code": 190}}, 400)
    assert message == "Bad token"
    assert code == "190"

    message, code = http.describe({"error": "invalid_grant", "error_description": "expired"}, 400)
    assert message == "expired"
    assert code == "invalid_grant"

    message, _ = http.describe({}, 503)
    assert "503" in message


@pytest.mark.parametrize("platform", ALL_PLATFORMS, ids=lambda p: p.value)
def test_registry_still_serves_mocks_while_credentials_are_absent(platform: Platform) -> None:
    registry.reset_cache()
    adapter = registry.adapter_for(platform)
    assert type(adapter).__name__ == "MockAdapter", (
        "With ENABLE_MOCK_PLATFORMS on outside production the registry must keep using mocks "
        "so a half-configured platform never posts for real"
    )
