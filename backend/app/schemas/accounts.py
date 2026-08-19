from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import AccountHealth, Platform
from app.schemas.common import ApiModel


class PlatformTargetOut(ApiModel):
    id: uuid.UUID
    kind: str
    external_id: str
    name: str
    is_default: bool


class AccountOut(ApiModel):
    id: uuid.UUID
    platform: Platform
    external_id: str
    handle: str
    display_name: str
    avatar_url: str | None = None
    profile_url: str | None = None
    health: AccountHealth
    health_detail: str | None = None
    is_mock: bool
    is_enabled: bool
    granted_scopes: list[str] = Field(default_factory=list)
    missing_scopes: list[str] = Field(default_factory=list)
    last_validated_at: datetime | None = None
    last_metrics_sync_at: datetime | None = None
    created_at: datetime
    token_state: str = "missing"
    token_expires_at: datetime | None = None
    targets: list[PlatformTargetOut] = Field(default_factory=list)


class TextLimits(BaseModel):
    max_chars: int
    hashtag_limit: int
    mention_limit: int
    links_clickable: bool
    link_counts_as_chars: int
    title_required: bool
    title_max_chars: int


class MediaLimits(BaseModel):
    required: bool
    allows_text_only: bool
    max_count: int
    requires_public_url: bool
    carousel_min: int
    carousel_max: int
    carousel_mixed: bool
    image_formats: list[str] = Field(default_factory=list)
    image_max_bytes: int = 0
    video_formats: list[str] = Field(default_factory=list)
    video_max_bytes: int = 0
    video_duration_min_s: float = 0
    video_duration_max_s: float = 0


class ConversationLimits(BaseModel):
    comments: bool
    dm: bool
    mentions: bool
    dm_window_hours: int | None = None
    private_reply: bool
    can_hide_comments: bool
    can_delete_comments: bool
    can_like_comments: bool
    human_only_outside_window: bool


class CapabilityOut(BaseModel):
    platform: Platform
    label: str
    color_slot: int
    scopes: list[str]
    text: TextLimits
    media: MediaLimits
    conversations: ConversationLimits
    variants: list[str]
    requires_target: bool
    target_kind: str
    supports_native_schedule: bool
    cost_model: str
    cost_per_post_usd: float
    cost_per_link_post_usd: float
    options: dict = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)
    configured: bool
    using_mock: bool
    missing_env: list[str] = Field(default_factory=list)


class ConnectStartResponse(BaseModel):
    authorize_url: str
    platform: Platform
    using_mock: bool


class QuotaOut(BaseModel):
    bucket: str
    used: int
    quota: int | None = None
    remaining: int | None = None
    resets_at: datetime | None = None
    detail: dict = Field(default_factory=dict)


class AccountHealthOut(BaseModel):
    account_id: uuid.UUID
    health: AccountHealth
    detail: str | None = None
    granted_scopes: list[str] = Field(default_factory=list)
    missing_scopes: list[str] = Field(default_factory=list)
    token_state: str
    quota: QuotaOut | None = None
