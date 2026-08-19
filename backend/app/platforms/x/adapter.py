from __future__ import annotations

import asyncio
import contextlib
from datetime import UTC, datetime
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
from app.platforms.capabilities import estimate_cost
from app.platforms.live_base import LiveAdapter, OAuthSpec, read_asset_bytes

API_BASE = "https://api.x.com"
UPLOAD_URL = "https://upload.x.com/1.1/media/upload.json"
CHUNK_BYTES = 4 * 1024 * 1024

POST_FIELDS = "public_metrics,non_public_metrics,organic_metrics,created_at"


class XAdapter(LiveAdapter):
    platform = Platform.X
    api_base = API_BASE
    oauth = OAuthSpec(
        authorize_url="https://x.com/i/oauth2/authorize",
        token_url="https://api.x.com/2/oauth2/token",
        scope_separator=" ",
        uses_pkce=True,
        client_auth="basic",
    )

    async def fetch_profile(self, token: TokenBundle) -> AccountProfile:
        payload = await self.http.request(
            "GET",
            "/2/users/me",
            token=token.access_token,
            params={"user.fields": "profile_image_url,public_metrics,username,name"},
            attempts=2,
        )
        data = payload.get("data") or {}
        username = str(data.get("username") or data.get("id") or "")
        if not username:
            raise PlatformError(
                "X returned no user record. The users.read scope is required.",
                error_class=ErrorClass.PERMISSION_DENIED,
                code="no_user",
                response=payload,
            )
        return AccountProfile(
            external_id=str(data["id"]),
            handle=username,
            display_name=str(data.get("name") or username),
            avatar_url=data.get("profile_image_url"),
            profile_url=f"https://x.com/{username}",
            extra={"public_metrics": data.get("public_metrics") or {}},
        )

    async def quota(self, token: TokenBundle, account_external_id: str) -> QuotaSnapshot:
        budget = float(self.credentials.extra.get("monthly_budget_usd") or 0.0)
        return QuotaSnapshot(
            bucket="monetary_budget",
            used=0,
            quota=int(budget) if budget else None,
            detail={
                "model": self.manifest.cost.model,
                "per_post_usd": self.manifest.cost.per_post_usd,
                "per_link_post_usd": self.manifest.cost.per_link_post_usd,
                "note": "Spend is tracked in the api_usage_ledger, this is the configured ceiling",
            },
        )

    async def publish(self, token: TokenBundle, job: PublishJob) -> PublishResult:
        media_ids: list[str] = []
        for item in job.media[: self.manifest.media.max_count]:
            media_ids.append(await self._upload_media(token, item))

        payload: dict[str, Any] = {"text": job.body}
        if media_ids:
            payload["media"] = {"media_ids": media_ids}
        if job.options.get("reply_settings"):
            payload["reply_settings"] = job.options["reply_settings"]
        if job.options.get("in_reply_to_post_id"):
            payload["reply"] = {"in_reply_to_tweet_id": job.options["in_reply_to_post_id"]}

        response = await self.http.request(
            "POST",
            "/2/tweets",
            token=token.access_token,
            json=payload,
            headers={"content-type": "application/json"},
            attempts=1,
        )
        data = response.get("data") or {}
        post_id = data.get("id")
        if not post_id:
            raise PlatformError(
                "X accepted the request but returned no post id",
                error_class=ErrorClass.UNKNOWN,
                code="missing_post_id",
                response=response,
            )

        handle = job.options.get("handle") or "i"
        return PublishResult(
            external_post_id=str(post_id),
            permalink=f"https://x.com/{handle}/status/{post_id}",
            published_at=datetime.now(UTC),
            units_consumed=1,
            monetary_cost_usd=estimate_cost(self.platform, job.body),
            raw=response,
        )

    async def _upload_media(self, token: TokenBundle, item: MediaRef) -> str:
        payload = await read_asset_bytes(self.http, item)
        media_category = "tweet_video" if item.kind == "video" else "tweet_image"

        init = await self.http.request(
            "POST",
            UPLOAD_URL,
            token=token.access_token,
            data={
                "command": "INIT",
                "total_bytes": str(len(payload)),
                "media_type": item.mime_type or "application/octet-stream",
                "media_category": media_category,
            },
            attempts=2,
        )
        media_id = init.get("media_id_string") or init.get("media_id")
        if not media_id:
            raise PlatformError(
                "X did not return a media id on INIT",
                error_class=ErrorClass.UNKNOWN,
                code="upload_init_failed",
                response=init,
            )

        for index, start in enumerate(range(0, len(payload), CHUNK_BYTES)):
            chunk = payload[start : start + CHUNK_BYTES]
            await self.http.request(
                "POST",
                UPLOAD_URL,
                token=token.access_token,
                data={
                    "command": "APPEND",
                    "media_id": str(media_id),
                    "segment_index": str(index),
                },
                files={"media": ("chunk", chunk, "application/octet-stream")},
                attempts=2,
            )

        finalized = await self.http.request(
            "POST",
            UPLOAD_URL,
            token=token.access_token,
            data={"command": "FINALIZE", "media_id": str(media_id)},
            attempts=2,
        )

        await self._await_processing(token, str(media_id), finalized)

        if item.alt_text:
            with contextlib.suppress(PlatformError):
                await self.http.request(
                    "POST",
                    "https://upload.x.com/1.1/media/metadata/create.json",
                    token=token.access_token,
                    json={"media_id": str(media_id), "alt_text": {"text": item.alt_text[:1000]}},
                    headers={"content-type": "application/json"},
                    attempts=1,
                )

        return str(media_id)

    async def _await_processing(
        self, token: TokenBundle, media_id: str, finalized: dict[str, Any]
    ) -> None:
        info = finalized.get("processing_info")
        waited = 0

        while info:
            state = str(info.get("state") or "")
            if state == "succeeded":
                return
            if state == "failed":
                raise PlatformError(
                    f"X could not process the media: {info.get('error', {}).get('message', state)}",
                    error_class=ErrorClass.VALIDATION_FAILED,
                    code="media_processing_failed",
                    response=info,
                )

            delay = int(info.get("check_after_secs") or 5)
            waited += delay
            if waited > self.manifest.publish.poll_timeout_s:
                raise PlatformError(
                    "X did not finish processing the media in time",
                    error_class=ErrorClass.MEDIA_PROCESSING,
                    code="media_processing_timeout",
                    retry_after_seconds=delay * 4,
                )
            await asyncio.sleep(delay)

            status = await self.http.request(
                "GET",
                UPLOAD_URL,
                token=token.access_token,
                params={"command": "STATUS", "media_id": media_id},
                attempts=2,
            )
            info = status.get("processing_info")

    async def fetch_post_metrics(self, token: TokenBundle, external_post_id: str) -> MetricSample:
        payload = await self.http.request(
            "GET",
            f"/2/tweets/{external_post_id}",
            token=token.access_token,
            params={"tweet.fields": POST_FIELDS},
            attempts=2,
        )
        data = payload.get("data") or {}
        public = data.get("public_metrics") or {}
        organic = data.get("organic_metrics") or {}
        non_public = data.get("non_public_metrics") or {}

        impressions = int(
            organic.get("impression_count") or non_public.get("impression_count") or 0
        )
        return MetricSample(
            captured_at=datetime.now(UTC),
            impressions=impressions,
            reach=impressions,
            likes=int(public.get("like_count") or 0),
            comments=int(public.get("reply_count") or 0),
            shares=int(public.get("retweet_count") or 0) + int(public.get("quote_count") or 0),
            saves=int(public.get("bookmark_count") or 0),
            clicks=int(organic.get("url_link_clicks") or non_public.get("url_link_clicks") or 0),
            video_views=int(public.get("impression_count") or 0) if data.get("attachments") else 0,
            raw=payload,
        )

    async def fetch_account_metrics(
        self, token: TokenBundle, account_external_id: str
    ) -> AccountMetricSample:
        payload = await self.http.request(
            "GET",
            f"/2/users/{account_external_id}",
            token=token.access_token,
            params={"user.fields": "public_metrics"},
            attempts=2,
        )
        metrics = ((payload.get("data") or {}).get("public_metrics")) or {}
        return AccountMetricSample(
            captured_at=datetime.now(UTC),
            followers=int(metrics.get("followers_count") or 0),
            following=int(metrics.get("following_count") or 0),
            raw=payload,
        )

    async def fetch_conversations(
        self, token: TokenBundle, account_external_id: str, cursor: str | None = None
    ) -> ConversationPage:
        params: dict[str, Any] = {
            "max_results": 25,
            "tweet.fields": "created_at,author_id,conversation_id,in_reply_to_user_id",
            "expansions": "author_id",
            "user.fields": "username,name",
        }
        if cursor:
            params["pagination_token"] = cursor

        try:
            payload = await self.http.request(
                "GET",
                f"/2/users/{account_external_id}/mentions",
                token=token.access_token,
                params=params,
                attempts=2,
            )
        except PlatformError as exc:
            if exc.error_class is ErrorClass.RATE_LIMITED:
                raise
            return ConversationPage(threads=[])

        users = {
            str(user["id"]): user
            for user in ((payload.get("includes") or {}).get("users") or [])
        }
        threads: list[ConversationThread] = []

        for entry in payload.get("data", []) or []:
            author_id = str(entry.get("author_id") or "")
            author = users.get(author_id, {})
            sent_at = _parse_time(entry.get("created_at")) or datetime.now(UTC)
            threads.append(
                ConversationThread(
                    kind="mention",
                    external_thread_id=str(entry["id"]),
                    participant_external_id=author_id,
                    participant_handle=author.get("username"),
                    participant_name=author.get("name"),
                    messages=[
                        InboundMessage(
                            external_id=str(entry["id"]),
                            body=str(entry.get("text") or ""),
                            sent_at=sent_at,
                            from_participant=True,
                            raw=entry,
                        )
                    ],
                    post_external_id=str(entry.get("conversation_id") or "") or None,
                    raw=entry,
                )
            )

        next_token = (payload.get("meta") or {}).get("next_token")
        return ConversationPage(threads=threads, next_cursor=next_token)

    async def send_reply(
        self,
        token: TokenBundle,
        *,
        thread: ConversationThread,
        body: str,
        mode: str = "reply",
    ) -> SendResult:
        if mode == "dm":
            payload = await self.http.request(
                "POST",
                f"/2/dm_conversations/with/{thread.participant_external_id}/messages",
                token=token.access_token,
                json={"text": body},
                headers={"content-type": "application/json"},
                attempts=1,
            )
            data = payload.get("data") or {}
            return SendResult(external_id=str(data.get("dm_event_id") or ""), raw=payload)

        payload = await self.http.request(
            "POST",
            "/2/tweets",
            token=token.access_token,
            json={"text": body, "reply": {"in_reply_to_tweet_id": thread.external_thread_id}},
            headers={"content-type": "application/json"},
            attempts=1,
        )
        data = payload.get("data") or {}
        return SendResult(external_id=str(data.get("id") or ""), raw=payload)

    async def apply_moderation(
        self, token: TokenBundle, *, external_comment_id: str, action: str
    ) -> None:
        if action != "like":
            raise PlatformError(
                "X only supports liking a post through the API, not hiding or deleting replies "
                "written by other accounts",
                error_class=ErrorClass.VALIDATION_FAILED,
                code="moderation_unsupported",
            )
        profile = await self.fetch_profile(token)
        await self.http.request(
            "POST",
            f"/2/users/{profile.external_id}/likes",
            token=token.access_token,
            json={"tweet_id": external_comment_id},
            headers={"content-type": "application/json"},
            attempts=1,
        )


def _parse_time(raw: Any) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
