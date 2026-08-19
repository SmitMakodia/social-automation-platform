from __future__ import annotations

import uuid

import pytest

from app.models.enums import AccountHealth, ErrorClass, Platform
from app.platforms import registry
from app.platforms.base import (
    AccountMetricSample,
    ConversationPage,
    MetricSample,
    PlatformAdapter,
    PlatformError,
    PublishJob,
    QuotaSnapshot,
    TokenBundle,
    backoff_delay,
    next_attempt_at,
)
from app.platforms.capabilities import manifest_for

ALL_PLATFORMS = list(Platform)


def _job(platform: Platform, account: str) -> PublishJob:
    return PublishJob(
        target_id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        platform=platform,
        account_external_id=account,
        body="A short post body",
        idempotency_key=uuid.uuid4(),
    )


@pytest.mark.parametrize("platform", ALL_PLATFORMS, ids=lambda p: p.value)
def test_adapter_satisfies_protocol(platform: Platform) -> None:
    adapter = registry.adapter_for(platform)
    assert isinstance(adapter, PlatformAdapter)
    assert adapter.platform is platform


@pytest.mark.parametrize("platform", ALL_PLATFORMS, ids=lambda p: p.value)
async def test_oauth_round_trip(platform: Platform) -> None:
    adapter = registry.adapter_for(platform)

    url = adapter.authorize_url(state="state-token")
    assert url.startswith("http")
    assert "state-token" in url

    token, profile = await adapter.exchange_code(code="auth-code")
    assert token.access_token
    assert profile.external_id
    assert profile.handle

    refreshed = await adapter.refresh(token)
    assert refreshed.access_token
    assert refreshed.expires_at is not None

    health = await adapter.validate(token)
    assert health.health is AccountHealth.HEALTHY
    assert set(health.granted_scopes) >= set(manifest_for(platform).scopes)


@pytest.mark.parametrize("platform", ALL_PLATFORMS, ids=lambda p: p.value)
async def test_publish_is_idempotent(platform: Platform) -> None:
    adapter = registry.adapter_for(platform)
    token, profile = await adapter.exchange_code(code="auth-code")

    job = _job(platform, profile.external_id)
    first = await adapter.publish(token, job)
    second = await adapter.publish(token, job)

    assert first.external_post_id == second.external_post_id
    assert first.permalink
    assert first.units_consumed >= 1


@pytest.mark.parametrize("platform", ALL_PLATFORMS, ids=lambda p: p.value)
async def test_distinct_jobs_produce_distinct_posts(platform: Platform) -> None:
    adapter = registry.adapter_for(platform)
    token, profile = await adapter.exchange_code(code="auth-code")

    a = await adapter.publish(token, _job(platform, profile.external_id))
    b = await adapter.publish(token, _job(platform, profile.external_id))
    assert a.external_post_id != b.external_post_id


@pytest.mark.parametrize("platform", ALL_PLATFORMS, ids=lambda p: p.value)
async def test_metrics_shape(platform: Platform) -> None:
    adapter = registry.adapter_for(platform)
    token, profile = await adapter.exchange_code(code="auth-code")
    published = await adapter.publish(token, _job(platform, profile.external_id))

    sample = await adapter.fetch_post_metrics(token, published.external_post_id)
    assert isinstance(sample, MetricSample)
    assert sample.reach >= 0
    assert sample.impressions >= sample.reach
    assert 0.0 <= sample.engagement_rate() <= 1.0

    account = await adapter.fetch_account_metrics(token, profile.external_id)
    assert isinstance(account, AccountMetricSample)
    assert account.followers >= 0


@pytest.mark.parametrize("platform", ALL_PLATFORMS, ids=lambda p: p.value)
async def test_quota_reporting(platform: Platform) -> None:
    adapter = registry.adapter_for(platform)
    token, profile = await adapter.exchange_code(code="auth-code")

    snapshot = await adapter.quota(token, profile.external_id)
    assert isinstance(snapshot, QuotaSnapshot)
    assert snapshot.used >= 0
    if snapshot.quota is not None:
        assert snapshot.remaining is not None
        assert snapshot.remaining <= snapshot.quota
    else:
        assert snapshot.has_room_for(10_000) is True


@pytest.mark.parametrize("platform", ALL_PLATFORMS, ids=lambda p: p.value)
async def test_targets_match_manifest_requirement(platform: Platform) -> None:
    adapter = registry.adapter_for(platform)
    token, _profile = await adapter.exchange_code(code="auth-code")
    manifest = manifest_for(platform)

    targets = await adapter.list_targets(token)
    if manifest.publish.requires_target:
        assert targets, f"{platform.value} requires a target but the adapter listed none"
        assert all(t.kind == manifest.publish.target_kind for t in targets)
        assert sum(1 for t in targets if t.is_default) <= 1


@pytest.mark.parametrize("platform", ALL_PLATFORMS, ids=lambda p: p.value)
async def test_conversations_respect_capability(platform: Platform) -> None:
    adapter = registry.adapter_for(platform)
    token, profile = await adapter.exchange_code(code="auth-code")
    manifest = manifest_for(platform)

    page = await adapter.fetch_conversations(token, profile.external_id)
    assert isinstance(page, ConversationPage)

    if not manifest.conversations.comments and not manifest.conversations.dm:
        assert page.threads == []

    for thread in page.threads:
        if thread.kind == "dm":
            assert manifest.conversations.dm
            if manifest.conversations.dm_window_hours:
                assert thread.window_expires_at is not None


@pytest.mark.parametrize("platform", ALL_PLATFORMS, ids=lambda p: p.value)
async def test_unsupported_moderation_is_refused(platform: Platform) -> None:
    adapter = registry.adapter_for(platform)
    token, _ = await adapter.exchange_code(code="auth-code")
    manifest = manifest_for(platform)

    if manifest.conversations.can_hide_comments:
        await adapter.moderate(token, external_comment_id="c1", action="hide")
    else:
        with pytest.raises(PlatformError) as exc:
            await adapter.moderate(token, external_comment_id="c1", action="hide")
        assert exc.value.error_class is ErrorClass.VALIDATION_FAILED


def test_backoff_is_bounded_and_grows() -> None:
    assert backoff_delay(1, base_seconds=10, max_seconds=600, jitter=False) == 10
    assert backoff_delay(2, base_seconds=10, max_seconds=600, jitter=False) == 20
    assert backoff_delay(3, base_seconds=10, max_seconds=600, jitter=False) == 40
    assert backoff_delay(20, base_seconds=10, max_seconds=600, jitter=False) == 600

    jittered = [backoff_delay(5, base_seconds=10, max_seconds=600) for _ in range(50)]
    assert all(1 <= value <= 160 for value in jittered)
    assert len(set(jittered)) > 1, "jitter must actually vary or retries stampede together"


def test_terminal_errors_are_not_retried() -> None:
    terminal = PlatformError("bad request", error_class=ErrorClass.VALIDATION_FAILED)
    assert terminal.is_terminal
    assert next_attempt_at(terminal, attempt=1) is None

    transient = PlatformError("boom", error_class=ErrorClass.TRANSIENT)
    assert not transient.is_terminal
    assert next_attempt_at(transient, attempt=1) is not None


def test_rate_limit_honours_retry_after() -> None:
    from datetime import UTC, datetime

    error = PlatformError(
        "slow down", error_class=ErrorClass.RATE_LIMITED, retry_after_seconds=42
    )
    assert error.is_deferrable
    when = next_attempt_at(error, attempt=1)
    assert when is not None
    delta = (when - datetime.now(UTC)).total_seconds()
    assert 40 <= delta <= 44, "a Retry-After header must win over the backoff curve"


def test_auth_expiry_flags_account_for_reconnect() -> None:
    error = PlatformError("token dead", error_class=ErrorClass.AUTH_EXPIRED)
    assert error.should_disconnect_account is True
    assert PlatformError("boom").should_disconnect_account is False


def test_all_platforms_fall_back_to_mock_without_credentials() -> None:
    statuses = {s.platform: s for s in registry.status()}
    assert len(statuses) == 9
    for platform, entry in statuses.items():
        if not entry.configured:
            assert entry.using_mock, f"{platform.value} has no credentials and must use the mock"
            assert entry.missing_env


def test_token_expiry_window() -> None:
    from datetime import UTC, datetime, timedelta

    soon = TokenBundle(access_token="a", expires_at=datetime.now(UTC) + timedelta(minutes=30))
    later = TokenBundle(access_token="a", expires_at=datetime.now(UTC) + timedelta(days=30))
    never = TokenBundle(access_token="a")

    assert soon.is_expiring_within(120) is True
    assert later.is_expiring_within(120) is False
    assert never.is_expiring_within(120) is False
