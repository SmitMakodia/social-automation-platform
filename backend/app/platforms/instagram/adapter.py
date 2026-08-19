from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from app.models.enums import ErrorClass, Platform
from app.platforms.base import (
    AccountMetricSample,
    AccountProfile,
    ConversationPage,
    ConversationThread,
    InboundMessage,
    MediaRef,
    MetricSample,
    PlatformError,
    PublishJob,
    PublishResult,
    QuotaSnapshot,
    SendResult,
    TokenBundle,
)
from app.platforms.live_base import OAuthSpec
from app.platforms.meta_base import GRAPH_BASE, GRAPH_VERSION, MetaAdapter

MEDIA_FIELDS = "id,permalink,media_type,timestamp"
POST_METRICS = "impressions,reach,likes,comments,shares,saved,total_interactions"
REEL_METRICS = "reach,likes,comments,shares,saved,plays,ig_reels_video_view_total_time"
ACCOUNT_METRICS = "impressions,reach,profile_views"


class InstagramAdapter(MetaAdapter):
    platform = Platform.INSTAGRAM
    oauth = OAuthSpec(
        authorize_url=f"https://www.facebook.com/{GRAPH_VERSION}/dialog/oauth",
        token_url=f"{GRAPH_BASE}/oauth/access_token",
        scope_separator=",",
        client_auth="body",
    )

    async def fetch_profile(self, token: TokenBundle) -> AccountProfile:
        account_id = await self.resolve_account_id(token)
        payload = await self.graph(
            "GET",
            f"/{account_id}",
            token=token,
            params={"fields": "id,username,name,profile_picture_url,followers_count"},
        )
        username = str(payload.get("username") or account_id)
        return AccountProfile(
            external_id=str(payload["id"]),
            handle=username,
            display_name=str(payload.get("name") or username),
            avatar_url=payload.get("profile_picture_url"),
            profile_url=f"https://www.instagram.com/{username}/",
            extra={"followers_count": payload.get("followers_count")},
        )

    async def resolve_account_id(self, token: TokenBundle) -> str:
        cached = (token.extra or {}).get("ig_user_id")
        if cached:
            return str(cached)

        pages = await self.graph(
            "GET",
            "/me/accounts",
            token=token,
            params={"fields": "id,name,instagram_business_account{id,username}", "limit": 100},
        )
        for page in pages.get("data", []) or []:
            linked = page.get("instagram_business_account") or {}
            if linked.get("id"):
                return str(linked["id"])

        raise PlatformError(
            "No Instagram professional account is linked to any Page this user manages. "
            "Link the Instagram account to a Facebook Page in Business Manager first.",
            error_class=ErrorClass.PERMISSION_DENIED,
            code="no_ig_account",
        )

    async def quota(self, token: TokenBundle, account_external_id: str) -> QuotaSnapshot:
        limits = self.manifest.limits
        fallback = limits.daily_publish or 25

        if not limits.daily_publish_dynamic:
            return QuotaSnapshot(bucket="daily_publish", used=0, quota=fallback)

        try:
            payload = await self.graph(
                "GET",
                f"/{account_external_id}/content_publishing_limit",
                token=token,
                params={"fields": "config,quota_usage"},
            )
        except PlatformError:
            return QuotaSnapshot(
                bucket="daily_publish",
                used=0,
                quota=fallback,
                detail={"source": "fallback", "reason": "limit endpoint unavailable"},
            )

        entries = payload.get("data") or [{}]
        entry = entries[0] if entries else {}
        config = entry.get("config") or {}
        quota = int(config.get("quota_total") or fallback)
        used = int(entry.get("quota_usage") or 0)

        return QuotaSnapshot(
            bucket="daily_publish",
            used=used,
            quota=quota,
            resets_at=datetime.now(UTC) + timedelta(hours=24),
            detail={"source": "content_publishing_limit", "config": config},
        )

    async def publish(self, token: TokenBundle, job: PublishJob) -> PublishResult:
        self.require_media(job)
        self.require_public_urls(job)

        account_id = job.account_external_id or await self.resolve_account_id(token)
        variant = (job.variant or "feed").lower()

        if len(job.media) > 1:
            container_id = await self._carousel_container(token, job, account_id)
        else:
            container_id = await self._single_container(token, job, account_id, variant)

        await self.poll_container(token, container_id)

        published = await self.graph(
            "POST",
            f"/{account_id}/media_publish",
            token=token,
            data={"creation_id": container_id},
        )
        media_id = published.get("id")
        if not media_id:
            raise PlatformError(
                "Instagram returned no media id after publish",
                error_class=ErrorClass.UNKNOWN,
                code="missing_media_id",
                response=published,
            )

        detail = await self.graph(
            "GET", f"/{media_id}", token=token, params={"fields": MEDIA_FIELDS}
        )

        return PublishResult(
            external_post_id=str(media_id),
            permalink=detail.get("permalink"),
            published_at=datetime.now(UTC),
            units_consumed=1,
            monetary_cost_usd=0.0,
            raw={"container": container_id, "media": detail},
        )

    def _container_fields(self, item: MediaRef, variant: str) -> dict[str, Any]:
        if item.kind == "video":
            fields: dict[str, Any] = {"video_url": item.public_url}
            fields["media_type"] = "REELS" if variant in {"reel", "reels"} else "VIDEO"
            if variant == "story":
                fields["media_type"] = "STORIES"
            return fields
        fields = {"image_url": item.public_url}
        if variant == "story":
            fields["media_type"] = "STORIES"
        return fields

    async def _single_container(
        self, token: TokenBundle, job: PublishJob, account_id: str, variant: str
    ) -> str:
        item = job.media[0]
        data = self._container_fields(item, variant)
        if variant != "story":
            data["caption"] = job.body
        if item.alt_text:
            data["alt_text"] = item.alt_text
        if job.options.get("location_id"):
            data["location_id"] = job.options["location_id"]

        created = await self.graph("POST", f"/{account_id}/media", token=token, data=data)
        container_id = created.get("id")
        if not container_id:
            raise PlatformError(
                "Instagram did not return a media container id",
                error_class=ErrorClass.UNKNOWN,
                code="missing_container",
                response=created,
            )
        return str(container_id)

    async def _carousel_container(
        self, token: TokenBundle, job: PublishJob, account_id: str
    ) -> str:
        rules = self.manifest.media
        children = job.media[: rules.carousel_max or rules.max_count]
        if len(children) < (rules.carousel_min or 2):
            raise PlatformError(
                f"An Instagram carousel needs at least {rules.carousel_min or 2} items",
                error_class=ErrorClass.VALIDATION_FAILED,
                code="carousel_too_small",
            )

        child_ids: list[str] = []
        for item in children:
            data = self._container_fields(item, "feed")
            data["is_carousel_item"] = "true"
            created = await self.graph("POST", f"/{account_id}/media", token=token, data=data)
            child_ids.append(str(created["id"]))

        for child_id in child_ids:
            await self.poll_container(token, child_id)

        parent = await self.graph(
            "POST",
            f"/{account_id}/media",
            token=token,
            data={
                "media_type": "CAROUSEL",
                "children": ",".join(child_ids),
                "caption": job.body,
            },
        )
        return str(parent["id"])

    async def fetch_post_metrics(self, token: TokenBundle, external_post_id: str) -> MetricSample:
        detail = await self.graph(
            "GET", f"/{external_post_id}", token=token, params={"fields": "media_product_type"}
        )
        is_reel = str(detail.get("media_product_type") or "").upper() == "REELS"
        metric = REEL_METRICS if is_reel else POST_METRICS

        try:
            payload = await self.graph(
                "GET",
                f"/{external_post_id}/insights",
                token=token,
                params={"metric": metric},
            )
        except PlatformError as exc:
            if exc.error_class is ErrorClass.VALIDATION_FAILED:
                return MetricSample(captured_at=datetime.now(UTC), raw={"unavailable": exc.message})
            raise

        return self.insights_to_sample(payload)

    async def fetch_account_metrics(
        self, token: TokenBundle, account_external_id: str
    ) -> AccountMetricSample:
        profile = await self.graph(
            "GET",
            f"/{account_external_id}",
            token=token,
            params={"fields": "followers_count,follows_count"},
        )
        insights = await self.graph(
            "GET",
            f"/{account_external_id}/insights",
            token=token,
            params={"metric": ACCOUNT_METRICS, "period": "day"},
        )
        sample = self.account_insights_to_sample(
            insights, int(profile.get("followers_count") or 0)
        )
        sample.following = int(profile.get("follows_count") or 0)
        return sample

    async def fetch_conversations(
        self, token: TokenBundle, account_external_id: str, cursor: str | None = None
    ) -> ConversationPage:
        params: dict[str, Any] = {
            "fields": "id,updated_time,participants,messages.limit(20)"
            "{id,message,from,created_time}",
            "platform": "instagram",
            "limit": 25,
        }
        if cursor:
            params["after"] = cursor

        payload = await self.graph(
            "GET", f"/{account_external_id}/conversations", token=token, params=params
        )

        window_hours = self.manifest.conversations.dm_window_hours
        threads: list[ConversationThread] = []

        for entry in payload.get("data", []) or []:
            participants = (entry.get("participants") or {}).get("data") or []
            other = next(
                (p for p in participants if str(p.get("id")) != account_external_id),
                participants[0] if participants else {},
            )
            messages = []
            latest: datetime | None = None
            for message in ((entry.get("messages") or {}).get("data") or [])[::-1]:
                sent_at = _parse_time(message.get("created_time")) or datetime.now(UTC)
                latest = sent_at
                messages.append(
                    InboundMessage(
                        external_id=str(message.get("id")),
                        body=str(message.get("message") or ""),
                        sent_at=sent_at,
                        from_participant=str((message.get("from") or {}).get("id"))
                        != account_external_id,
                        raw=message,
                    )
                )

            threads.append(
                ConversationThread(
                    kind="dm",
                    external_thread_id=str(entry["id"]),
                    participant_external_id=str(other.get("id") or "unknown"),
                    participant_handle=other.get("username"),
                    participant_name=other.get("name") or other.get("username"),
                    messages=messages,
                    window_expires_at=(
                        (latest or datetime.now(UTC)) + timedelta(hours=window_hours)
                        if window_hours
                        else None
                    ),
                    raw=entry,
                )
            )

        after = ((payload.get("paging") or {}).get("cursors") or {}).get("after")
        return ConversationPage(threads=threads, next_cursor=after)

    async def send_reply(
        self,
        token: TokenBundle,
        *,
        thread: ConversationThread,
        body: str,
        mode: str = "reply",
    ) -> SendResult:
        if mode == "private_reply":
            spec = self.manifest.conversations
            if not spec.private_reply:
                raise PlatformError(
                    "Instagram private replies are disabled for this platform",
                    error_class=ErrorClass.VALIDATION_FAILED,
                    code="private_reply_unsupported",
                )
            payload = await self.graph(
                "POST",
                "/me/messages",
                token=token,
                data={
                    "recipient": f'{{"comment_id":"{thread.external_thread_id}"}}',
                    "message": f'{{"text":{_json_string(body)}}}',
                },
            )
        elif mode == "dm":
            payload = await self.graph(
                "POST",
                "/me/messages",
                token=token,
                data={
                    "recipient": f'{{"id":"{thread.participant_external_id}"}}',
                    "message": f'{{"text":{_json_string(body)}}}',
                },
            )
        else:
            payload = await self.graph(
                "POST",
                f"/{thread.external_thread_id}/replies",
                token=token,
                data={"message": body},
            )

        return SendResult(
            external_id=str(payload.get("message_id") or payload.get("id") or ""), raw=payload
        )

    async def apply_moderation(
        self, token: TokenBundle, *, external_comment_id: str, action: str
    ) -> None:
        if action in {"hide", "unhide"}:
            await self.graph(
                "POST",
                f"/{external_comment_id}",
                token=token,
                data={"hide": "true" if action == "hide" else "false"},
            )
            return
        if action == "delete":
            await self.graph("DELETE", f"/{external_comment_id}", token=token)


def _json_string(value: str) -> str:
    import json

    return json.dumps(value)


def _parse_time(raw: Any) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
