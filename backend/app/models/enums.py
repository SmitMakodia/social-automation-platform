from __future__ import annotations

from enum import StrEnum

from sqlalchemy import Enum as SAEnum


def pg_enum(enum_class: type[StrEnum], name: str) -> SAEnum:
    return SAEnum(
        enum_class,
        name=name,
        native_enum=False,
        length=40,
        values_callable=lambda cls: [member.value for member in cls],
        validate_strings=True,
    )


class Platform(StrEnum):
    FACEBOOK = "facebook"
    INSTAGRAM = "instagram"
    THREADS = "threads"
    LINKEDIN = "linkedin"
    X = "x"
    YOUTUBE = "youtube"
    TIKTOK = "tiktok"
    PINTEREST = "pinterest"
    REDDIT = "reddit"


class WorkspaceRole(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    EDITOR = "editor"
    APPROVER = "approver"
    VIEWER = "viewer"


class AccountHealth(StrEnum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    NEEDS_RECONNECT = "needs_reconnect"
    REVOKED = "revoked"
    DISABLED = "disabled"


class MediaSource(StrEnum):
    UPLOAD = "upload"
    DRIVE = "drive"
    URL = "url"
    GENERATED = "generated"


class MediaKind(StrEnum):
    IMAGE = "image"
    VIDEO = "video"
    DOCUMENT = "document"


class PostStatus(StrEnum):
    DRAFT = "draft"
    IN_REVIEW = "in_review"
    CHANGES_REQUESTED = "changes_requested"
    APPROVED = "approved"
    SCHEDULED = "scheduled"
    PUBLISHING = "publishing"
    PUBLISHED = "published"
    PARTIALLY_FAILED = "partially_failed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TargetStatus(StrEnum):
    DRAFT = "draft"
    SCHEDULED = "scheduled"
    PUBLISHING = "publishing"
    PUBLISHED = "published"
    FAILED = "failed"
    DEFERRED = "deferred"
    CANCELLED = "cancelled"


class ApprovalAction(StrEnum):
    SUBMITTED = "submitted"
    APPROVED = "approved"
    REJECTED = "rejected"
    CHANGES_REQUESTED = "changes_requested"
    COMMENT = "comment"


class ErrorClass(StrEnum):
    AUTH_EXPIRED = "auth_expired"
    RATE_LIMITED = "rate_limited"
    QUOTA_EXHAUSTED = "quota_exhausted"
    VALIDATION_FAILED = "validation_failed"
    MEDIA_PROCESSING = "media_processing"
    TRANSIENT = "transient"
    DUPLICATE_CONTENT = "duplicate_content"
    PERMISSION_DENIED = "permission_denied"
    UNKNOWN = "unknown"


class ConversationKind(StrEnum):
    COMMENT = "comment"
    DM = "dm"
    MENTION = "mention"
    STORY_REPLY = "story_reply"
    REVIEW = "review"


class ConversationStatus(StrEnum):
    OPEN = "open"
    SNOOZED = "snoozed"
    CLOSED = "closed"
    SPAM = "spam"


class MessageDirection(StrEnum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class SentBy(StrEnum):
    HUMAN = "human"
    AUTOMATION = "automation"
    AI = "ai"
    CONTACT = "contact"


class Sentiment(StrEnum):
    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"
    UNKNOWN = "unknown"


class AutomationTrigger(StrEnum):
    COMMENT_CREATED = "comment_created"
    DM_RECEIVED = "dm_received"
    MENTION_CREATED = "mention_created"
    STORY_REPLY = "story_reply"
    FOLLOWER_GAINED = "follower_gained"
    POST_PUBLISHED = "post_published"
    POST_FAILED = "post_failed"
    SCHEDULE = "schedule"
    WEBHOOK = "webhook"
    SHEET_ROW_ADDED = "sheet_row_added"
    MANUAL = "manual"


class AutomationRunStatus(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    HALTED = "halted"
    SKIPPED = "skipped"


class ScheduleKind(StrEnum):
    METRICS_POLL = "metrics_poll"
    SHEET_SYNC = "sheet_sync"
    AUTOMATION = "automation"
    RECURRING_POST = "recurring_post"


class AiKind(StrEnum):
    CAPTION = "caption"
    REWRITE = "rewrite"
    HASHTAGS = "hashtags"
    ALT_TEXT = "alt_text"
    REPLY_DRAFT = "reply_draft"
    CLASSIFY = "classify"
    IDEAS = "ideas"


class SheetSyncMode(StrEnum):
    IMPORT_ONCE = "import_once"
    CONTINUOUS = "continuous"


class NotificationKind(StrEnum):
    PUBLISH_FAILED = "publish_failed"
    ACCOUNT_DEGRADED = "account_degraded"
    APPROVAL_REQUESTED = "approval_requested"
    APPROVAL_DECIDED = "approval_decided"
    QUOTA_WARNING = "quota_warning"
    BUDGET_WARNING = "budget_warning"
    AUTOMATION_HALTED = "automation_halted"
    MENTION_RECEIVED = "mention_received"
