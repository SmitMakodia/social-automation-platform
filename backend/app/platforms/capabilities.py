from __future__ import annotations

import re
from dataclasses import dataclass
from dataclasses import field as dc_field
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml

from app.models.enums import Platform

MANIFEST_DIR = Path(__file__).parent / "manifests"

Severity = Literal["error", "warning", "info"]

_URL_RE = re.compile(r"https?://[^\s<>\"]+", re.IGNORECASE)
_HASHTAG_RE = re.compile(r"(?:^|\s)#([A-Za-z0-9_]+)")
_MENTION_RE = re.compile(r"(?:^|\s)@([A-Za-z0-9_.]+)")


@dataclass(frozen=True, slots=True)
class Issue:
    severity: Severity
    code: str
    message: str
    field: str = "body"
    detail: dict[str, Any] = dc_field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "field": self.field,
            "detail": self.detail,
        }


@dataclass(frozen=True, slots=True)
class MediaSpec:
    formats: tuple[str, ...] = ()
    max_bytes: int = 0
    min_px: int = 0
    max_px: int = 0
    aspect_min: float = 0.0
    aspect_max: float = 0.0
    duration_min_s: float = 0.0
    duration_max_s: float = 0.0
    codecs: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> MediaSpec | None:
        if not raw:
            return None
        aspect = raw.get("aspect") or [0.0, 0.0]
        duration = raw.get("duration_s") or [0.0, 0.0]
        return cls(
            formats=tuple(raw.get("formats", ())),
            max_bytes=int(raw.get("max_bytes", 0)),
            min_px=int(raw.get("min_px", 0)),
            max_px=int(raw.get("max_px", 0)),
            aspect_min=float(aspect[0]),
            aspect_max=float(aspect[1]),
            duration_min_s=float(duration[0]),
            duration_max_s=float(duration[1]),
            codecs=tuple(raw.get("codecs", ())),
        )


@dataclass(frozen=True, slots=True)
class TextSpec:
    max_chars: int = 0
    min_chars: int = 0
    hashtag_limit: int = 0
    mention_limit: int = 0
    links_clickable: bool = True
    link_counts_as_chars: int = 0
    title_max_chars: int = 0
    title_required: bool = False


@dataclass(frozen=True, slots=True)
class MediaRules:
    required: bool = False
    max_count: int = 1
    image: MediaSpec | None = None
    video: MediaSpec | None = None
    carousel_min: int = 0
    carousel_max: int = 0
    carousel_mixed: bool = False
    requires_public_url: bool = False
    allows_text_only: bool = True


@dataclass(frozen=True, slots=True)
class PublishSpec:
    flow: str = "single_shot"
    poll_field: str = ""
    poll_terminal: tuple[str, ...] = ()
    poll_interval_s: int = 5
    poll_timeout_s: int = 300
    variants: tuple[str, ...] = ()
    supports_native_schedule: bool = False
    supports_edit: bool = False
    supports_delete: bool = False
    requires_target: bool = False
    target_kind: str = ""


@dataclass(frozen=True, slots=True)
class LimitSpec:
    daily_publish: int | None = None
    daily_publish_dynamic: bool = False
    daily_publish_endpoint: str = ""
    requests_per_window: int | None = None
    window_seconds: int = 900
    messaging_per_second: float | None = None


@dataclass(frozen=True, slots=True)
class ConversationSpec:
    comments: bool = False
    dm: bool = False
    mentions: bool = False
    dm_window_hours: int | None = None
    private_reply: bool = False
    private_reply_once_per_comment: bool = False
    private_reply_max_comment_age_days: int | None = None
    can_hide_comments: bool = False
    can_delete_comments: bool = False
    can_like_comments: bool = False
    human_only_outside_window: bool = False


@dataclass(frozen=True, slots=True)
class CostSpec:
    model: str = "free"
    per_post_usd: float = 0.0
    per_link_post_usd: float = 0.0
    per_read_usd: float = 0.0
    quota_units_per_publish: int = 0
    daily_quota_units: int = 0


@dataclass(frozen=True, slots=True)
class CapabilityManifest:
    platform: Platform
    label: str
    color_slot: int
    scopes: tuple[str, ...]
    text: TextSpec
    media: MediaRules
    publish: PublishSpec
    limits: LimitSpec
    conversations: ConversationSpec
    cost: CostSpec
    option_schema: dict[str, Any] = dc_field(default_factory=dict)
    notes: tuple[str, ...] = ()

    def variant_or_default(self, variant: str | None) -> str | None:
        if not self.publish.variants:
            return None
        if variant and variant in self.publish.variants:
            return variant
        return self.publish.variants[0]


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def _build(raw: dict[str, Any]) -> CapabilityManifest:
    text = raw.get("text", {})
    media = raw.get("media", {})
    publish = raw.get("publish", {})
    limits = raw.get("limits", {})
    conversations = raw.get("conversations", {})
    cost = raw.get("cost", {})
    carousel = media.get("carousel", {}) or {}
    daily = limits.get("daily_publish", {}) or {}
    rate = limits.get("rate", {}) or {}
    private_reply = conversations.get("private_reply", {}) or {}

    return CapabilityManifest(
        platform=Platform(raw["platform"]),
        label=raw.get("label", raw["platform"].title()),
        color_slot=int(raw.get("color_slot", 1)),
        scopes=tuple(raw.get("scopes", ())),
        text=TextSpec(
            max_chars=int(text.get("max_chars", 0)),
            min_chars=int(text.get("min_chars", 0)),
            hashtag_limit=int(text.get("hashtag_limit", 0)),
            mention_limit=int(text.get("mention_limit", 0)),
            links_clickable=bool(text.get("links_clickable", True)),
            link_counts_as_chars=int(text.get("link_counts_as_chars", 0)),
            title_max_chars=int(text.get("title_max_chars", 0)),
            title_required=bool(text.get("title_required", False)),
        ),
        media=MediaRules(
            required=bool(media.get("required", False)),
            max_count=int(media.get("max_count", 1)),
            image=MediaSpec.from_dict(media.get("image")),
            video=MediaSpec.from_dict(media.get("video")),
            carousel_min=int(carousel.get("min", 0)),
            carousel_max=int(carousel.get("max", 0)),
            carousel_mixed=bool(carousel.get("mixed_media", False)),
            requires_public_url=bool(media.get("requires_public_url", False)),
            allows_text_only=bool(media.get("allows_text_only", True)),
        ),
        publish=PublishSpec(
            flow=publish.get("flow", "single_shot"),
            poll_field=(publish.get("poll", {}) or {}).get("field", ""),
            poll_terminal=tuple((publish.get("poll", {}) or {}).get("terminal", ())),
            poll_interval_s=int((publish.get("poll", {}) or {}).get("interval_s", 5)),
            poll_timeout_s=int((publish.get("poll", {}) or {}).get("timeout_s", 300)),
            variants=tuple(publish.get("variants", ())),
            supports_native_schedule=bool(publish.get("supports_native_schedule", False)),
            supports_edit=bool(publish.get("supports_edit", False)),
            supports_delete=bool(publish.get("supports_delete", False)),
            requires_target=bool(publish.get("requires_target", False)),
            target_kind=publish.get("target_kind", ""),
        ),
        limits=LimitSpec(
            daily_publish=daily.get("fallback"),
            daily_publish_dynamic=bool(daily.get("dynamic", False)),
            daily_publish_endpoint=daily.get("endpoint", ""),
            requests_per_window=rate.get("requests_per_window"),
            window_seconds=int(rate.get("window_seconds", 900)),
            messaging_per_second=rate.get("messaging_per_second"),
        ),
        conversations=ConversationSpec(
            comments=bool(conversations.get("comments", False)),
            dm=bool(conversations.get("dm", False)),
            mentions=bool(conversations.get("mentions", False)),
            dm_window_hours=conversations.get("dm_window_hours"),
            private_reply=bool(private_reply.get("enabled", False)),
            private_reply_once_per_comment=bool(private_reply.get("once_per_comment", False)),
            private_reply_max_comment_age_days=private_reply.get("max_comment_age_days"),
            can_hide_comments=bool(conversations.get("can_hide_comments", False)),
            can_delete_comments=bool(conversations.get("can_delete_comments", False)),
            can_like_comments=bool(conversations.get("can_like_comments", False)),
            human_only_outside_window=bool(conversations.get("human_only_outside_window", False)),
        ),
        cost=CostSpec(
            model=cost.get("model", "free"),
            per_post_usd=float(cost.get("per_post_usd", 0.0)),
            per_link_post_usd=float(cost.get("per_link_post_usd", 0.0)),
            per_read_usd=float(cost.get("per_read_usd", 0.0)),
            quota_units_per_publish=int(cost.get("quota_units_per_publish", 0)),
            daily_quota_units=int(cost.get("daily_quota_units", 0)),
        ),
        option_schema=raw.get("options", {}) or {},
        notes=tuple(raw.get("notes", ())),
    )


@lru_cache(maxsize=1)
def all_manifests() -> dict[Platform, CapabilityManifest]:
    manifests: dict[Platform, CapabilityManifest] = {}
    for path in sorted(MANIFEST_DIR.glob("*.yaml")):
        manifest = _build(_load_yaml(path))
        manifests[manifest.platform] = manifest
    missing = set(Platform) - set(manifests)
    if missing:
        raise RuntimeError(f"missing capability manifests: {sorted(p.value for p in missing)}")
    return manifests


def manifest_for(platform: Platform) -> CapabilityManifest:
    return all_manifests()[platform]


def effective_length(body: str, spec: TextSpec) -> int:
    if spec.link_counts_as_chars <= 0:
        return len(body)
    total = len(body)
    for match in _URL_RE.finditer(body):
        total += spec.link_counts_as_chars - len(match.group(0))
    return total


def count_hashtags(body: str) -> int:
    return len(_HASHTAG_RE.findall(body))


def count_mentions(body: str) -> int:
    return len(_MENTION_RE.findall(body))


def has_link(body: str) -> bool:
    return bool(_URL_RE.search(body))


@dataclass(slots=True)
class MediaCandidate:
    kind: str
    mime_type: str
    byte_size: int
    width: int | None = None
    height: int | None = None
    duration_ms: int | None = None
    public_url: str | None = None
    filename: str = ""

    @property
    def extension(self) -> str:
        return self.filename.rsplit(".", 1)[-1].lower() if "." in self.filename else ""

    @property
    def aspect(self) -> float | None:
        if not self.width or not self.height:
            return None
        return round(self.width / self.height, 4)


def _check_media_item(
    item: MediaCandidate, spec: MediaSpec | None, rules: MediaRules, index: int
) -> list[Issue]:
    issues: list[Issue] = []
    label = f"media[{index}]"

    if spec is None:
        return [
            Issue(
                "error",
                "media_kind_unsupported",
                f"This platform does not accept {item.kind} media",
                label,
            )
        ]

    if spec.formats and item.extension and item.extension not in spec.formats:
        issues.append(
            Issue(
                "error",
                "media_format_unsupported",
                f"{item.extension.upper()} is not accepted, use {', '.join(spec.formats).upper()}",
                label,
                {"accepted": list(spec.formats)},
            )
        )

    if spec.max_bytes and item.byte_size > spec.max_bytes:
        issues.append(
            Issue(
                "error",
                "media_too_large",
                f"File is {item.byte_size // 1048576} MB, limit is {spec.max_bytes // 1048576} MB",
                label,
                {"max_bytes": spec.max_bytes, "actual_bytes": item.byte_size},
            )
        )

    if spec.min_px and item.width and item.height and min(item.width, item.height) < spec.min_px:
        issues.append(
            Issue(
                "error",
                "media_too_small",
                f"Shortest side must be at least {spec.min_px}px",
                label,
                {"min_px": spec.min_px},
            )
        )

    aspect = item.aspect
    if (
        aspect is not None
        and spec.aspect_min
        and spec.aspect_max
        and not (spec.aspect_min <= aspect <= spec.aspect_max)
    ):
        issues.append(
                Issue(
                    "error",
                    "media_aspect_out_of_range",
                    f"Aspect ratio {aspect} is outside {spec.aspect_min} to {spec.aspect_max}",
                    label,
                    {"aspect": aspect, "min": spec.aspect_min, "max": spec.aspect_max},
                )
            )

    if item.duration_ms is not None and (spec.duration_min_s or spec.duration_max_s):
        seconds = item.duration_ms / 1000
        if spec.duration_min_s and seconds < spec.duration_min_s:
            issues.append(
                Issue(
                    "error",
                    "media_too_short",
                    f"Video must be at least {spec.duration_min_s:g}s",
                    label,
                    {"min_seconds": spec.duration_min_s, "actual_seconds": round(seconds, 2)},
                )
            )
        if spec.duration_max_s and seconds > spec.duration_max_s:
            issues.append(
                Issue(
                    "error",
                    "media_too_long",
                    f"Video must be at most {spec.duration_max_s:g}s",
                    label,
                    {"max_seconds": spec.duration_max_s, "actual_seconds": round(seconds, 2)},
                )
            )

    if rules.requires_public_url and not item.public_url:
        issues.append(
            Issue(
                "error",
                "media_needs_public_url",
                "This platform fetches media itself and needs a public HTTPS URL",
                label,
            )
        )

    return issues


def validate(
    platform: Platform,
    *,
    body: str,
    media: list[MediaCandidate] | None = None,
    options: dict[str, Any] | None = None,
    title: str | None = None,
    publish_target_id: str | None = None,
) -> list[Issue]:
    manifest = manifest_for(platform)
    items = media or []
    options = options or {}
    issues: list[Issue] = []

    length = effective_length(body, manifest.text)
    if manifest.text.max_chars and length > manifest.text.max_chars:
        issues.append(
            Issue(
                "error",
                "text_too_long",
                f"{length} characters exceeds the {manifest.text.max_chars} limit",
                "body",
                {"limit": manifest.text.max_chars, "actual": length},
            )
        )
    if manifest.text.min_chars and length < manifest.text.min_chars and not items:
        issues.append(
            Issue(
                "error",
                "text_too_short",
                f"Needs at least {manifest.text.min_chars} characters",
                "body",
            )
        )

    hashtags = count_hashtags(body)
    if manifest.text.hashtag_limit and hashtags > manifest.text.hashtag_limit:
        issues.append(
            Issue(
                "error",
                "too_many_hashtags",
                f"{hashtags} hashtags exceeds the {manifest.text.hashtag_limit} limit",
                "body",
                {"limit": manifest.text.hashtag_limit, "actual": hashtags},
            )
        )

    mentions = count_mentions(body)
    if manifest.text.mention_limit and mentions > manifest.text.mention_limit:
        issues.append(
            Issue(
                "error",
                "too_many_mentions",
                f"{mentions} mentions exceeds the {manifest.text.mention_limit} limit",
                "body",
                {"limit": manifest.text.mention_limit, "actual": mentions},
            )
        )

    if has_link(body) and not manifest.text.links_clickable:
        issues.append(
            Issue(
                "warning",
                "links_not_clickable",
                "Links in the caption are not clickable on this platform",
                "body",
            )
        )

    if manifest.text.title_required and not (title or "").strip():
        issues.append(Issue("error", "title_required", "A title is required", "title"))
    if manifest.text.title_max_chars and title and len(title) > manifest.text.title_max_chars:
        issues.append(
            Issue(
                "error",
                "title_too_long",
                f"Title exceeds {manifest.text.title_max_chars} characters",
                "title",
            )
        )

    if manifest.media.required and not items:
        issues.append(Issue("error", "media_required", "This platform requires media", "media"))
    if not manifest.media.allows_text_only and not items:
        issues.append(Issue("error", "media_required", "Text-only posts are not supported", "media"))
    if not body.strip() and not items:
        issues.append(Issue("error", "empty_post", "Add text or media before publishing", "body"))

    if len(items) > manifest.media.max_count:
        issues.append(
            Issue(
                "error",
                "too_many_media",
                f"{len(items)} attachments exceeds the {manifest.media.max_count} limit",
                "media",
                {"limit": manifest.media.max_count, "actual": len(items)},
            )
        )

    if len(items) > 1:
        if manifest.media.carousel_max == 0:
            issues.append(
                Issue("error", "carousel_unsupported", "Multiple attachments are not supported", "media")
            )
        elif len(items) > manifest.media.carousel_max:
            issues.append(
                Issue(
                    "error",
                    "carousel_too_long",
                    f"Carousels hold at most {manifest.media.carousel_max} items",
                    "media",
                )
            )
        elif len(items) < manifest.media.carousel_min:
            issues.append(
                Issue(
                    "error",
                    "carousel_too_short",
                    f"Carousels need at least {manifest.media.carousel_min} items",
                    "media",
                )
            )
        if not manifest.media.carousel_mixed and len({item.kind for item in items}) > 1:
            issues.append(
                Issue(
                    "error",
                    "carousel_mixed_media",
                    "Mixing images and video in one carousel is not supported",
                    "media",
                )
            )

    for index, item in enumerate(items):
        spec = manifest.media.image if item.kind == "image" else manifest.media.video
        issues.extend(_check_media_item(item, spec, manifest.media, index))

    if manifest.publish.requires_target and not publish_target_id:
        issues.append(
            Issue(
                "error",
                "target_required",
                f"Select a {manifest.publish.target_kind or 'destination'} first",
                "publish_target_id",
            )
        )

    for key, rule in manifest.option_schema.items():
        value = options.get(key)
        is_missing = key not in options or value is None or value == ""
        if rule.get("required") and is_missing:
            issues.append(
                Issue(
                    "error",
                    "option_required",
                    rule.get("message", f"{key} is required"),
                    f"options.{key}",
                )
            )
        choices = rule.get("choices")
        if choices and value is not None and value not in choices:
            issues.append(
                Issue(
                    "error",
                    "option_invalid",
                    f"{key} must be one of {', '.join(map(str, choices))}",
                    f"options.{key}",
                    {"choices": choices},
                )
            )

    return issues


def blocking(issues: list[Issue]) -> list[Issue]:
    return [issue for issue in issues if issue.severity == "error"]


def estimate_cost(platform: Platform, body: str) -> float:
    cost = manifest_for(platform).cost
    if cost.model != "per_action":
        return 0.0
    return cost.per_link_post_usd if has_link(body) else cost.per_post_usd
