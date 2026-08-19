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
    MetricSample,
    PlatformError,
    PublishJob,
    PublishResult,
    PublishTarget,
    SendResult,
    TokenBundle,
)
from app.platforms.live_base import OAuthSpec
from app.platforms.meta_base import GRAPH_BASE, GRAPH_VERSION, MetaAdapter

POST_INSIGHTS = (
    "post_impressions,post_impressions_unique,post_clicks,"
    "post_reactions_by_type_total,post_video_views"
)
PAGE_INSIGHTS = "page_impressions,page_impressions_unique,page_views_total"


class FacebookAdapter(MetaAdapter):
    platform = Platform.FACEBOOK
    oauth = OAuthSpec(
        authorize_url=f"https://www.facebook.com/{GRAPH_VERSION}/dialog/oauth",
        token_url=f"{GRAPH_BASE}/oauth/access_token",
        scope_separator=",",
        client_auth="body",
    )

    async def fetch_profile(self, token: TokenBundle) -> AccountProfile:
        payload = await self.graph(
            "GET",
            "/me",
            token=token,
            params={"fields": "id,name,link,picture{url}"},
        )
        picture = (payload.get("picture") or {}).get("data") or {}
        return AccountProfile(
            external_id=str(payload["id"]),
            handle=str(payload.get("name") or payload["id"]).lower().replace(" ", "."),
            display_name=str(payload.get("name") or "Facebook user"),
            avatar_url=picture.get("url"),
            profile_url=payload.get("link"),
            extra={"scopes": token.scopes},
        )

    async def list_targets(self, token: TokenBundle) -> list[PublishTarget]:
        payload = await self.graph(
            "GET",
            "/me/accounts",
            token=token,
            params={"fields": "id,name,access_token,category,tasks,link", "limit": 100},
        )
        targets: list[PublishTarget] = []
        for index, page in enumerate(payload.get("data", []) or []):
            tasks = page.get("tasks") or []
            targets.append(
                PublishTarget(
                    kind="page",
                    external_id=str(page["id"]),
                    name=str(page.get("name") or page["id"]),
                    is_default=index == 0,
                    metadata={
                        "category": page.get("category"),
                        "link": page.get("link"),
                        "can_create_content": "CREATE_CONTENT" in tasks,
                        "page_access_token": page.get("access_token"),
                    },
                )
            )
        return targets

    async def page_token(self, token: TokenBundle, page_id: str) -> TokenBundle:
        cached = (token.extra or {}).get("page_tokens") or {}
        if page_id in cached:
            return TokenBundle(access_token=str(cached[page_id]), scopes=token.scopes)

        payload = await self.graph(
            "GET",
            f"/{page_id}",
            token=token,
            params={"fields": "access_token"},
        )
        page_access = payload.get("access_token")
        if not page_access:
            raise PlatformError(
                "No page access token was returned. The user is probably not an admin of "
                "this page, or pages_manage_posts was never granted.",
                error_class=ErrorClass.PERMISSION_DENIED,
                code="no_page_token",
            )
        return TokenBundle(access_token=str(page_access), scopes=token.scopes)

    async def publish(self, token: TokenBundle, job: PublishJob) -> PublishResult:
        page_id = self.require_target(job)
        page = await self.page_token(token, page_id)

        images = [item for item in job.media if item.kind == "image"]
        videos = [item for item in job.media if item.kind == "video"]

        if videos:
            result = await self._publish_video(page, job, page_id, videos[0])
        elif len(images) == 1:
            result = await self._publish_photo(page, job, page_id, images[0])
        elif len(images) > 1:
            result = await self._publish_album(page, job, page_id, images)
        else:
            result = await self._publish_text(page, job, page_id)

        return result

    async def _publish_text(
        self, page: TokenBundle, job: PublishJob, page_id: str
    ) -> PublishResult:
        payload = await self.graph(
            "POST",
            f"/{page_id}/feed",
            token=page,
            data=self._with_idempotency({"message": job.body}, job),
        )
        return self._result(payload.get("id") or payload.get("post_id"), page_id, payload)

    async def _publish_photo(
        self, page: TokenBundle, job: PublishJob, page_id: str, image: Any
    ) -> PublishResult:
        data = self._with_idempotency({"caption": job.body, "url": image.public_url}, job)
        if not image.public_url:
            raise PlatformError(
                "Facebook needs a reachable URL for the image",
                error_class=ErrorClass.VALIDATION_FAILED,
                code="public_url_required",
            )
        payload = await self.graph("POST", f"/{page_id}/photos", token=page, data=data)
        return self._result(payload.get("post_id") or payload.get("id"), page_id, payload)

    async def _publish_album(
        self, page: TokenBundle, job: PublishJob, page_id: str, images: list[Any]
    ) -> PublishResult:
        media_ids: list[str] = []
        for image in images[: self.manifest.media.max_count]:
            uploaded = await self.graph(
                "POST",
                f"/{page_id}/photos",
                token=page,
                data={"url": image.public_url, "published": "false"},
            )
            media_ids.append(str(uploaded["id"]))

        data: dict[str, Any] = {"message": job.body}
        for index, media_id in enumerate(media_ids):
            data[f"attached_media[{index}]"] = f'{{"media_fbid":"{media_id}"}}'

        payload = await self.graph(
            "POST", f"/{page_id}/feed", token=page, data=self._with_idempotency(data, job)
        )
        return self._result(payload.get("id"), page_id, payload)

    async def _publish_video(
        self, page: TokenBundle, job: PublishJob, page_id: str, video: Any
    ) -> PublishResult:
        if not video.public_url:
            raise PlatformError(
                "Facebook pulls video from a URL, so the asset needs a public HTTPS URL",
                error_class=ErrorClass.VALIDATION_FAILED,
                code="public_url_required",
            )
        payload = await self.http.request(
            "POST",
            f"https://graph-video.facebook.com/{self.graph_version}/{page_id}/videos",
            token=page.access_token,
            data=self._with_idempotency(
                {"file_url": video.public_url, "description": job.body}, job
            ),
        )
        return self._result(payload.get("id"), page_id, payload)

    def _with_idempotency(self, data: dict[str, Any], job: PublishJob) -> dict[str, Any]:
        if job.idempotency_key:
            data["client_mutation_id"] = str(job.idempotency_key)
        return data

    def _result(self, raw_id: Any, page_id: str, payload: dict[str, Any]) -> PublishResult:
        if not raw_id:
            raise PlatformError(
                "Facebook accepted the request but returned no post id",
                error_class=ErrorClass.UNKNOWN,
                code="missing_post_id",
                response=payload,
            )
        post_id = str(raw_id)
        numeric = post_id.split("_")[-1]
        return PublishResult(
            external_post_id=post_id,
            permalink=f"https://www.facebook.com/{page_id}/posts/{numeric}",
            published_at=datetime.now(UTC),
            units_consumed=1,
            monetary_cost_usd=0.0,
            raw=payload,
        )

    async def fetch_post_metrics(self, token: TokenBundle, external_post_id: str) -> MetricSample:
        payload = await self.graph(
            "GET",
            f"/{external_post_id}/insights",
            token=token,
            params={"metric": POST_INSIGHTS},
        )
        sample = self.insights_to_sample(payload)

        values = {
            str(entry.get("name")): (entry.get("values") or [{}])[-1].get("value", 0)
            for entry in payload.get("data", []) or []
        }
        reactions = values.get("post_reactions_by_type_total") or {}
        likes = sum(int(v) for v in reactions.values()) if isinstance(reactions, dict) else 0

        return MetricSample(
            captured_at=sample.captured_at,
            impressions=int(values.get("post_impressions") or 0),
            reach=int(values.get("post_impressions_unique") or 0),
            likes=likes,
            comments=sample.comments,
            shares=sample.shares,
            saves=0,
            clicks=int(values.get("post_clicks") or 0),
            video_views=int(values.get("post_video_views") or 0),
            watch_time_ms=0,
            raw=payload,
        )

    async def fetch_account_metrics(
        self, token: TokenBundle, account_external_id: str
    ) -> AccountMetricSample:
        page = await self.page_token(token, account_external_id)
        profile = await self.graph(
            "GET",
            f"/{account_external_id}",
            token=page,
            params={"fields": "followers_count,fan_count"},
        )
        insights = await self.graph(
            "GET",
            f"/{account_external_id}/insights",
            token=page,
            params={"metric": PAGE_INSIGHTS, "period": "day"},
        )
        followers = int(profile.get("followers_count") or profile.get("fan_count") or 0)
        return self.account_insights_to_sample(insights, followers)

    async def fetch_conversations(
        self, token: TokenBundle, account_external_id: str, cursor: str | None = None
    ) -> ConversationPage:
        page = await self.page_token(token, account_external_id)
        params: dict[str, Any] = {
            "fields": "id,updated_time,message_count,participants,messages.limit(20)"
            "{id,message,from,created_time}",
            "limit": 25,
        }
        if cursor:
            params["after"] = cursor

        payload = await self.graph(
            "GET", f"/{account_external_id}/conversations", token=page, params=params
        )

        threads: list[ConversationThread] = []
        window_hours = self.manifest.conversations.dm_window_hours

        for entry in payload.get("data", []) or []:
            participants = (entry.get("participants") or {}).get("data") or []
            other = next(
                (p for p in participants if str(p.get("id")) != account_external_id),
                participants[0] if participants else {},
            )
            messages = []
            latest = None
            for message in ((entry.get("messages") or {}).get("data") or [])[::-1]:
                sent_at = _parse_time(message.get("created_time"))
                latest = sent_at or latest
                messages.append(
                    InboundMessage(
                        external_id=str(message.get("id")),
                        body=str(message.get("message") or ""),
                        sent_at=sent_at or datetime.now(UTC),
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
                    participant_handle=other.get("username") or other.get("name"),
                    participant_name=other.get("name"),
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
        if mode == "dm":
            payload = await self.graph(
                "POST",
                f"/{thread.external_thread_id}/messages",
                token=token,
                data={"message": body},
            )
        elif mode in {"reply", "comment"}:
            payload = await self.graph(
                "POST",
                f"/{thread.external_thread_id}/comments",
                token=token,
                data={"message": body},
            )
        else:
            raise PlatformError(
                f"Facebook has no {mode} mode",
                error_class=ErrorClass.VALIDATION_FAILED,
                code="mode_unsupported",
            )
        return SendResult(external_id=str(payload.get("id") or ""), raw=payload)

    async def apply_moderation(
        self, token: TokenBundle, *, external_comment_id: str, action: str
    ) -> None:
        if action in {"hide", "unhide"}:
            await self.graph(
                "POST",
                f"/{external_comment_id}",
                token=token,
                data={"is_hidden": "true" if action == "hide" else "false"},
            )
            return
        if action == "delete":
            await self.graph("DELETE", f"/{external_comment_id}", token=token)
            return
        if action == "like":
            await self.graph("POST", f"/{external_comment_id}/likes", token=token)


def _parse_time(raw: Any) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
