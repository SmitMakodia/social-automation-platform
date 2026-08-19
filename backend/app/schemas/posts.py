from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import ApprovalAction, ErrorClass, Platform, PostStatus, TargetStatus
from app.schemas.common import ApiModel
from app.schemas.media import MediaAssetOut


class TargetInput(BaseModel):
    social_account_id: uuid.UUID
    body: str | None = None
    variant: str | None = None
    platform_target_id: uuid.UUID | None = None
    platform_options: dict = Field(default_factory=dict)
    media_ids: list[uuid.UUID] = Field(default_factory=list)


class CreatePostRequest(BaseModel):
    title: str = Field(default="", max_length=240)
    master_body: str = Field(default="", max_length=50000)
    timezone: str = Field(default="UTC", max_length=64)
    campaign_id: uuid.UUID | None = None
    scheduled_at: datetime | None = None
    tags: list[str] = Field(default_factory=list)
    targets: list[TargetInput] = Field(default_factory=list)


class UpdatePostRequest(BaseModel):
    version: int = Field(ge=1)
    title: str | None = Field(default=None, max_length=240)
    master_body: str | None = Field(default=None, max_length=50000)
    timezone: str | None = Field(default=None, max_length=64)
    campaign_id: uuid.UUID | None = None
    scheduled_at: datetime | None = None
    tags: list[str] | None = None
    targets: list[TargetInput] | None = None


class PreflightIssue(BaseModel):
    severity: str
    code: str
    message: str
    field: str
    detail: dict = Field(default_factory=dict)


class TargetOut(ApiModel):
    id: uuid.UUID
    social_account_id: uuid.UUID
    platform: Platform
    body: str
    body_is_overridden: bool
    variant: str | None = None
    platform_target_id: uuid.UUID | None = None
    platform_options: dict = Field(default_factory=dict)
    status: TargetStatus
    scheduled_at: datetime | None = None
    published_at: datetime | None = None
    external_post_id: str | None = None
    permalink: str | None = None
    attempt_count: int
    next_attempt_at: datetime | None = None
    last_error_class: ErrorClass | None = None
    last_error_message: str | None = None
    defer_reason: str | None = None
    media: list[MediaAssetOut] = Field(default_factory=list)
    issues: list[PreflightIssue] = Field(default_factory=list)
    blocking_count: int = 0
    character_count: int = 0
    character_limit: int = 0


class ApprovalOut(ApiModel):
    id: uuid.UUID
    actor_id: uuid.UUID | None = None
    action: ApprovalAction
    comment: str | None = None
    post_version: int | None = None
    created_at: datetime


class PostOut(ApiModel):
    id: uuid.UUID
    title: str
    master_body: str
    status: PostStatus
    timezone: str
    version: int
    campaign_id: uuid.UUID | None = None
    scheduled_at: datetime | None = None
    published_at: datetime | None = None
    approved_at: datetime | None = None
    approved_by_id: uuid.UUID | None = None
    created_by_id: uuid.UUID | None = None
    tags: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    targets: list[TargetOut] = Field(default_factory=list)


class PostDetail(PostOut):
    approvals: list[ApprovalOut] = Field(default_factory=list)


class PostSummary(ApiModel):
    id: uuid.UUID
    title: str
    status: PostStatus
    scheduled_at: datetime | None = None
    published_at: datetime | None = None
    campaign_id: uuid.UUID | None = None
    platforms: list[Platform] = Field(default_factory=list)
    target_count: int = 0
    failed_count: int = 0
    created_at: datetime


class ScheduleRequest(BaseModel):
    scheduled_at: datetime | None = None


class DecisionRequest(BaseModel):
    action: ApprovalAction
    comment: str | None = Field(default=None, max_length=4000)


class SubmitRequest(BaseModel):
    comment: str | None = Field(default=None, max_length=4000)


class PreflightResponse(BaseModel):
    targets: dict[str, list[PreflightIssue]] = Field(default_factory=dict)
    blocking_total: int = 0
    estimated_cost_usd: float = 0.0


class CalendarItem(BaseModel):
    post_id: uuid.UUID
    target_id: uuid.UUID
    title: str
    platform: Platform
    color_slot: int
    status: TargetStatus
    post_status: PostStatus
    scheduled_at: datetime
    published_at: datetime | None = None
    campaign_id: uuid.UUID | None = None
    permalink: str | None = None


class RescheduleRequest(BaseModel):
    scheduled_at: datetime
