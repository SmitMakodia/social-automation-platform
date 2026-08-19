from __future__ import annotations

import asyncio
import hashlib
import math
import random
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from app.core.config import settings
from app.models.enums import AccountHealth, ErrorClass, Platform
from app.platforms.base import (
    AccountHealthReport,
    AccountMetricSample,
    AccountProfile,
    ConversationPage,
    ConversationThread,
    InboundMessage,
    MetricSample,
    PlatformError,
    PublishJob,
    PublishResult,
    PublishTarget,
    QuotaSnapshot,
    SendResult,
    TokenBundle,
)
from app.platforms.capabilities import estimate_cost, manifest_for

WORKSPACE_TOKEN = "{workspace}"

TARGET_KINDS: dict[Platform, tuple[str, list[str]]] = {
    Platform.FACEBOOK: ("page", [f"{WORKSPACE_TOKEN} page", f"{WORKSPACE_TOKEN} secondary page"]),
    Platform.LINKEDIN: ("author", [f"{WORKSPACE_TOKEN} company page", "Personal profile"]),
    Platform.PINTEREST: (
        "board",
        [f"{WORKSPACE_TOKEN} main board", "Guides", "Behind the scenes"],
    ),
    Platform.REDDIT: ("subreddit", ["r/test", "r/AskReddit", "r/smallbusiness"]),
    Platform.YOUTUBE: ("channel", [f"{WORKSPACE_TOKEN} channel"]),
}

SAMPLE_COMMENTS = [
    "Do you ship to Canada?",
    "What is the price on this one?",
    "This looks incredible, well done",
    "How long does delivery take?",
    "Is this available in store or online only?",
    "Not what I expected honestly",
    "Can you share the recipe?",
]


def _seed(*parts: str) -> random.Random:
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
    return random.Random(int(digest[:16], 16))


def _saturating_growth(ceiling: int, hours: float, half_life_hours: float = 8.0) -> int:
    if hours <= 0:
        return 0
    return int(ceiling * (1 - math.exp(-hours / half_life_hours)))


class MockAdapter:
    def __init__(self, platform: Platform) -> None:
        self.platform = platform
        self.manifest = manifest_for(platform)

    def _maybe_fail(self, operation: str, key: str) -> None:
        rate = settings.mock_failure_rate
        if rate <= 0:
            return
        rng = _seed("failure", self.platform.value, operation, key)
        if rng.random() >= rate:
            return
        error_class = rng.choice(
            [
                ErrorClass.TRANSIENT,
                ErrorClass.RATE_LIMITED,
                ErrorClass.MEDIA_PROCESSING,
                ErrorClass.VALIDATION_FAILED,
            ]
        )
        raise PlatformError(
            f"Simulated {error_class.value} on {self.platform.value} {operation}",
            error_class=error_class,
            code=f"mock_{error_class.value}",
            http_status=429 if error_class is ErrorClass.RATE_LIMITED else 500,
            retry_after_seconds=30 if error_class is ErrorClass.RATE_LIMITED else None,
        )

    def authorize_url(self, *, state: str, code_challenge: str | None = None) -> str:
        query = urlencode({"state": state, "mock": "1", "platform": self.platform.value})
        return f"{settings.app_base_url}/api/v1/oauth/{self.platform.value}/mock-consent?{query}"

    async def exchange_code(
        self, *, code: str, code_verifier: str | None = None
    ) -> tuple[TokenBundle, AccountProfile]:
        rng = _seed("account", self.platform.value, code)
        handle = f"{WORKSPACE_TOKEN}_{self.platform.value}"
        external_id = f"mock_{self.platform.value}_{rng.randrange(10**9, 10**10)}"

        token = TokenBundle(
            access_token=f"mock-access-{external_id}",
            refresh_token=f"mock-refresh-{external_id}",
            expires_at=datetime.now(UTC) + timedelta(days=60),
            scopes=list(self.manifest.scopes),
            extra={"mock": True},
        )
        profile = AccountProfile(
            external_id=external_id,
            handle=handle,
            display_name=WORKSPACE_TOKEN,
            avatar_url=None,
            profile_url=f"https://example.invalid/{self.platform.value}/{external_id}",
            extra={"mock": True},
        )
        return token, profile

    async def refresh(self, token: TokenBundle) -> TokenBundle:
        return TokenBundle(
            access_token=token.access_token,
            refresh_token=token.refresh_token,
            token_type=token.token_type,
            expires_at=datetime.now(UTC) + timedelta(days=60),
            scopes=token.scopes,
            extra=token.extra,
        )

    async def validate(self, token: TokenBundle) -> AccountHealthReport:
        granted = list(self.manifest.scopes)
        return AccountHealthReport(
            health=AccountHealth.HEALTHY,
            detail="Simulated connection, no live credentials in use",
            granted_scopes=granted,
            missing_scopes=[],
        )

    async def list_targets(self, token: TokenBundle) -> list[PublishTarget]:
        entry = TARGET_KINDS.get(self.platform)
        if entry is None:
            return []
        kind, names = entry
        return [
            PublishTarget(
                kind=kind,
                external_id=f"mock_{kind}_{index}",
                name=name,
                is_default=index == 0,
                metadata={"mock": True},
            )
            for index, name in enumerate(names)
        ]

    async def quota(self, token: TokenBundle, account_external_id: str) -> QuotaSnapshot:
        limits = self.manifest.limits
        quota = limits.daily_publish
        rng = _seed("quota", self.platform.value, account_external_id, datetime.now(UTC).strftime("%Y%m%d%H"))
        used = rng.randrange(0, max(1, (quota or 100) // 3))
        now = datetime.now(UTC)
        return QuotaSnapshot(
            bucket="daily_publish",
            used=used,
            quota=quota,
            resets_at=(now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0),
            detail={"mock": True, "dynamic": limits.daily_publish_dynamic},
        )

    async def publish(self, token: TokenBundle, job: PublishJob) -> PublishResult:
        key = str(job.idempotency_key or job.target_id)
        self._maybe_fail("publish", key)

        if self.manifest.publish.flow in {
            "container_then_publish",
            "init_then_upload_then_poll",
            "resumable_upload",
        }:
            await asyncio.sleep(min(settings.mock_container_delay_seconds, 5))

        rng = _seed("post", self.platform.value, key)
        external_post_id = f"mock_{self.platform.value}_post_{rng.randrange(10**11, 10**12)}"

        return PublishResult(
            external_post_id=external_post_id,
            permalink=f"https://example.invalid/{self.platform.value}/p/{external_post_id}",
            published_at=datetime.now(UTC),
            units_consumed=self.manifest.cost.quota_units_per_publish or 1,
            monetary_cost_usd=estimate_cost(self.platform, job.body),
            raw={"mock": True, "flow": self.manifest.publish.flow},
        )

    async def fetch_post_metrics(
        self, token: TokenBundle, external_post_id: str
    ) -> MetricSample:
        self._maybe_fail("metrics", external_post_id)
        rng = _seed("metrics", self.platform.value, external_post_id)

        published_seed = rng.random()
        ceiling_reach = int(1200 + published_seed * 24000)
        hours = max(0.0, rng.uniform(1, 4) + _hours_since_seed(external_post_id))

        reach = _saturating_growth(ceiling_reach, hours)
        impressions = int(reach * rng.uniform(1.15, 1.9))
        engagement_ratio = rng.uniform(0.012, 0.085)
        engaged = int(reach * engagement_ratio)

        likes = int(engaged * 0.68)
        comments = int(engaged * 0.14)
        shares = int(engaged * 0.10)
        saves = int(engaged * 0.08)
        clicks = int(reach * rng.uniform(0.002, 0.02))
        is_video = self.platform in {Platform.YOUTUBE, Platform.TIKTOK}
        video_views = int(reach * rng.uniform(0.4, 0.9)) if is_video else 0

        sample = MetricSample(
            captured_at=datetime.now(UTC),
            impressions=impressions,
            reach=reach,
            likes=likes,
            comments=comments,
            shares=shares,
            saves=saves,
            clicks=clicks,
            video_views=video_views,
            watch_time_ms=video_views * rng.randrange(4000, 45000) if is_video else 0,
            raw={"mock": True, "hours_since_publish": round(hours, 2)},
        )
        return sample

    async def fetch_account_metrics(
        self, token: TokenBundle, account_external_id: str
    ) -> AccountMetricSample:
        day = datetime.now(UTC).strftime("%Y%m%d")
        rng = _seed("account_metrics", self.platform.value, account_external_id)
        base = rng.randrange(4200, 96000)
        drift = _seed("drift", account_external_id, day).randrange(-40, 180)
        return AccountMetricSample(
            captured_at=datetime.now(UTC),
            followers=max(0, base + drift),
            following=rng.randrange(80, 1400),
            profile_views=rng.randrange(120, 5400),
            impressions=rng.randrange(4000, 220000),
            reach=rng.randrange(3000, 180000),
            raw={"mock": True},
        )

    async def fetch_conversations(
        self, token: TokenBundle, account_external_id: str, cursor: str | None = None
    ) -> ConversationPage:
        if not (self.manifest.conversations.comments or self.manifest.conversations.dm):
            return ConversationPage(threads=[])

        window = datetime.now(UTC).strftime("%Y%m%d%H")
        rng = _seed("inbox", self.platform.value, account_external_id, window, cursor or "")
        threads: list[ConversationThread] = []

        for index in range(rng.randrange(0, 4)):
            kind = "comment" if self.manifest.conversations.comments else "dm"
            if self.manifest.conversations.dm and rng.random() < 0.4:
                kind = "dm"
            thread_id = f"mock_{kind}_{rng.randrange(10**10, 10**11)}"
            sent_at = datetime.now(UTC) - timedelta(minutes=rng.randrange(1, 900))
            window_hours = self.manifest.conversations.dm_window_hours
            threads.append(
                ConversationThread(
                    kind=kind,
                    external_thread_id=thread_id,
                    participant_external_id=f"mock_user_{rng.randrange(10**8, 10**9)}",
                    participant_handle=f"visitor_{rng.randrange(100, 999)}",
                    participant_name=f"Visitor {rng.randrange(100, 999)}",
                    messages=[
                        InboundMessage(
                            external_id=f"{thread_id}_m{index}",
                            body=rng.choice(SAMPLE_COMMENTS),
                            sent_at=sent_at,
                            from_participant=True,
                            raw={"mock": True},
                        )
                    ],
                    window_expires_at=(
                        sent_at + timedelta(hours=window_hours) if window_hours else None
                    ),
                    raw={"mock": True},
                )
            )

        return ConversationPage(threads=threads, next_cursor=None)

    async def send_reply(
        self,
        token: TokenBundle,
        *,
        thread: ConversationThread,
        body: str,
        mode: str = "reply",
    ) -> SendResult:
        self._maybe_fail("send_reply", thread.external_thread_id)
        if mode == "private_reply" and not self.manifest.conversations.private_reply:
            raise PlatformError(
                f"{self.manifest.label} does not support private replies",
                error_class=ErrorClass.VALIDATION_FAILED,
                code="private_reply_unsupported",
            )
        if mode == "dm" and not self.manifest.conversations.dm:
            raise PlatformError(
                f"{self.manifest.label} has no direct message API",
                error_class=ErrorClass.VALIDATION_FAILED,
                code="dm_unsupported",
            )
        rng = _seed("reply", thread.external_thread_id, body)
        return SendResult(
            external_id=f"mock_reply_{rng.randrange(10**10, 10**11)}",
            sent_at=datetime.now(UTC),
            raw={"mock": True, "mode": mode},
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


def _hours_since_seed(external_post_id: str) -> float:
    rng = _seed("age", external_post_id)
    return rng.uniform(0, 96)


def build_mock_registry() -> dict[Platform, MockAdapter]:
    return {platform: MockAdapter(platform) for platform in Platform}


def _self_check() -> None:
    import asyncio as _asyncio

    async def run() -> None:
        adapter = MockAdapter(Platform.INSTAGRAM)
        token, profile = await adapter.exchange_code(code="abc")
        assert profile.external_id.startswith("mock_instagram_")
        assert token.access_token

        again_token, again_profile = await adapter.exchange_code(code="abc")
        assert again_profile.external_id == profile.external_id, "mock must be deterministic"

        import uuid as _uuid

        key = _uuid.uuid4()
        job = PublishJob(
            target_id=_uuid.uuid4(),
            workspace_id=_uuid.uuid4(),
            platform=Platform.INSTAGRAM,
            account_external_id=profile.external_id,
            body="hello world",
            idempotency_key=key,
        )
        first = await adapter.publish(token, job)
        second = await adapter.publish(token, job)
        assert first.external_post_id == second.external_post_id, (
            "same idempotency key must map to the same external post id"
        )

        metrics = await adapter.fetch_post_metrics(token, first.external_post_id)
        assert metrics.reach > 0
        assert metrics.engagement_rate() >= 0
        repeat = await adapter.fetch_post_metrics(token, first.external_post_id)
        assert repeat.reach == metrics.reach

        x_adapter = MockAdapter(Platform.X)
        link_job = PublishJob(
            target_id=_uuid.uuid4(),
            workspace_id=_uuid.uuid4(),
            platform=Platform.X,
            account_external_id="a",
            body="look https://example.com",
            idempotency_key=_uuid.uuid4(),
        )
        result = await x_adapter.publish(token, link_job)
        assert result.monetary_cost_usd == 0.20, "a link post must be priced at the link rate"

        threads_adapter = MockAdapter(Platform.THREADS)
        thread = ConversationThread(
            kind="comment",
            external_thread_id="t1",
            participant_external_id="p1",
            participant_handle="h",
            participant_name="n",
            messages=[],
        )
        try:
            await threads_adapter.send_reply(token, thread=thread, body="hi", mode="dm")
        except PlatformError as exc:
            assert exc.code == "dm_unsupported"
        else:
            raise AssertionError("Threads has no DM API and must refuse the send")

        print("mock adapter self-check passed")

    _asyncio.run(run())


if __name__ == "__main__":
    _self_check()
