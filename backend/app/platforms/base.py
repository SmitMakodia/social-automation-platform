from __future__ import annotations

import random
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol, runtime_checkable

from app.models.enums import AccountHealth, ErrorClass, Platform

TERMINAL_ERRORS = frozenset(
    {
        ErrorClass.VALIDATION_FAILED,
        ErrorClass.DUPLICATE_CONTENT,
        ErrorClass.PERMISSION_DENIED,
    }
)

RETRYABLE_ERRORS = frozenset({ErrorClass.TRANSIENT, ErrorClass.UNKNOWN})

DEFERRABLE_ERRORS = frozenset({ErrorClass.RATE_LIMITED, ErrorClass.QUOTA_EXHAUSTED})


class PlatformError(Exception):
    def __init__(
        self,
        message: str,
        *,
        error_class: ErrorClass = ErrorClass.UNKNOWN,
        code: str | None = None,
        http_status: int | None = None,
        retry_after_seconds: int | None = None,
        response: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.error_class = error_class
        self.code = code
        self.http_status = http_status
        self.retry_after_seconds = retry_after_seconds
        self.response = response or {}

    @property
    def is_terminal(self) -> bool:
        return self.error_class in TERMINAL_ERRORS

    @property
    def is_deferrable(self) -> bool:
        return self.error_class in DEFERRABLE_ERRORS

    @property
    def should_disconnect_account(self) -> bool:
        return self.error_class is ErrorClass.AUTH_EXPIRED

    def __repr__(self) -> str:
        return f"PlatformError({self.error_class.value}: {self.message})"


def backoff_delay(
    attempt: int, base_seconds: int = 15, max_seconds: int = 3600, jitter: bool = True
) -> int:
    raw = min(base_seconds * (2 ** max(0, attempt - 1)), max_seconds)
    if not jitter:
        return raw
    return max(1, int(random.uniform(raw * 0.5, raw)))


def next_attempt_at(
    error: PlatformError, attempt: int, base_seconds: int = 15, max_seconds: int = 3600
) -> datetime | None:
    if error.is_terminal:
        return None
    now = datetime.now(UTC)
    if error.retry_after_seconds is not None:
        return now + timedelta(seconds=min(error.retry_after_seconds, max_seconds))
    return now + timedelta(seconds=backoff_delay(attempt, base_seconds, max_seconds))


@dataclass(slots=True)
class TokenBundle:
    access_token: str
    refresh_token: str | None = None
    token_type: str = "bearer"
    expires_at: datetime | None = None
    refresh_expires_at: datetime | None = None
    scopes: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    def is_expiring_within(self, minutes: int) -> bool:
        if self.expires_at is None:
            return False
        return self.expires_at <= datetime.now(UTC) + timedelta(minutes=minutes)


@dataclass(slots=True)
class AccountProfile:
    external_id: str
    handle: str
    display_name: str
    avatar_url: str | None = None
    profile_url: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class AccountHealthReport:
    health: AccountHealth
    detail: str | None = None
    granted_scopes: list[str] = field(default_factory=list)
    missing_scopes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class PublishTarget:
    kind: str
    external_id: str
    name: str
    is_default: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class MediaRef:
    asset_id: uuid.UUID
    kind: str
    mime_type: str
    public_url: str | None
    local_path: str | None
    byte_size: int
    width: int | None = None
    height: int | None = None
    duration_ms: int | None = None
    alt_text: str | None = None


@dataclass(slots=True)
class PublishJob:
    target_id: uuid.UUID
    workspace_id: uuid.UUID
    platform: Platform
    account_external_id: str
    body: str
    media: list[MediaRef] = field(default_factory=list)
    options: dict[str, Any] = field(default_factory=dict)
    variant: str | None = None
    publish_target_id: str | None = None
    idempotency_key: uuid.UUID | None = None
    attempt: int = 1

    @property
    def has_link(self) -> bool:
        return "http://" in self.body or "https://" in self.body


@dataclass(slots=True)
class PublishResult:
    external_post_id: str
    permalink: str | None = None
    published_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    units_consumed: int = 1
    monetary_cost_usd: float = 0.0
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class MetricSample:
    captured_at: datetime
    impressions: int = 0
    reach: int = 0
    likes: int = 0
    comments: int = 0
    shares: int = 0
    saves: int = 0
    clicks: int = 0
    video_views: int = 0
    watch_time_ms: int = 0
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def engagement_total(self) -> int:
        return self.likes + self.comments + self.shares + self.saves + self.clicks

    def engagement_rate(self) -> float:
        denominator = self.reach or self.impressions
        if denominator <= 0:
            return 0.0
        return round(self.engagement_total / denominator, 6)


@dataclass(slots=True)
class AccountMetricSample:
    captured_at: datetime
    followers: int = 0
    following: int = 0
    profile_views: int = 0
    impressions: int = 0
    reach: int = 0
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class InboundMessage:
    external_id: str
    body: str
    sent_at: datetime
    from_participant: bool = True
    media_urls: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ConversationThread:
    kind: str
    external_thread_id: str
    participant_external_id: str
    participant_handle: str | None
    participant_name: str | None
    messages: list[InboundMessage]
    post_external_id: str | None = None
    window_expires_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ConversationPage:
    threads: list[ConversationThread]
    next_cursor: str | None = None


@dataclass(slots=True)
class SendResult:
    external_id: str
    sent_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class QuotaSnapshot:
    bucket: str
    used: int
    quota: int | None
    resets_at: datetime | None = None
    detail: dict[str, Any] = field(default_factory=dict)

    @property
    def remaining(self) -> int | None:
        if self.quota is None:
            return None
        return max(0, self.quota - self.used)

    def has_room_for(self, count: int = 1) -> bool:
        remaining = self.remaining
        return True if remaining is None else remaining >= count


@runtime_checkable
class PlatformAdapter(Protocol):
    platform: Platform

    def authorize_url(self, *, state: str, code_challenge: str | None = None) -> str: ...

    async def exchange_code(
        self, *, code: str, code_verifier: str | None = None
    ) -> tuple[TokenBundle, AccountProfile]: ...

    async def refresh(self, token: TokenBundle) -> TokenBundle: ...

    async def validate(self, token: TokenBundle) -> AccountHealthReport: ...

    async def list_targets(self, token: TokenBundle) -> list[PublishTarget]: ...

    async def quota(self, token: TokenBundle, account_external_id: str) -> QuotaSnapshot: ...

    async def publish(self, token: TokenBundle, job: PublishJob) -> PublishResult: ...

    async def fetch_post_metrics(
        self, token: TokenBundle, external_post_id: str
    ) -> MetricSample: ...

    async def fetch_account_metrics(
        self, token: TokenBundle, account_external_id: str
    ) -> AccountMetricSample: ...

    async def fetch_conversations(
        self, token: TokenBundle, account_external_id: str, cursor: str | None = None
    ) -> ConversationPage: ...

    async def send_reply(
        self,
        token: TokenBundle,
        *,
        thread: ConversationThread,
        body: str,
        mode: str = "reply",
    ) -> SendResult: ...

    async def moderate(
        self, token: TokenBundle, *, external_comment_id: str, action: str
    ) -> None: ...
