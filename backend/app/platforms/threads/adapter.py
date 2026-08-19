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
    QuotaSnapshot,
    SendResult,
    TokenBundle,
)
from app.platforms.live_base import OAuthSpec
from app.platforms.meta_base import MetaAdapter

THREADS_BASE = "https://graph.threads.net/v1.0"
POST_METRICS = "views,likes,replies,reposts,quotes,shares"


class ThreadsAdapter(MetaAdapter):
    platform = Platform.THREADS
    api_base = THREADS_BASE
    oauth = OAuthSpec(
        authorize_url="https://threads.net/oauth/authorize",
        token_url="https://graph.threads.net/oauth/access_token",
        scope_separator=",",
        client_auth="body",
    )

    async def refresh(self, token: TokenBundle) -> TokenBundle:
        payload = await self.http.request(
            "GET",
            "/refresh_access_token",
            params={"grant_type": "th_refresh_token", "access_token": token.access_token},
            attempts=2,
        )
        return self.token_from_payload(payload, previous=token)

    async def exchange_code(
        self, *, code: str, code_verifier: str | None = None
    ) -> tuple[TokenBundle, AccountProfile]:
        credentials = self.require_credentials()
        short_lived = await self.http.request(
            "POST",
            "https://graph.threads.net/oauth/access_token",
            data={
                "client_id": credentials.client_id,
                "client_secret": credentials.client_secret,
                "grant_type": "authorization_code",
                "redirect_uri": self.redirect_uri,
                "code": code,
            },
            headers={"content-type": "application/x-www-form-urlencoded"},
            attempts=2,
        )
        long_lived = await self.http.request(
            "GET",
            "/access_token",
            params={
                "grant_type": "th_exchange_token",
                "client_secret": credentials.client_secret,
                "access_token": short_lived.get("access_token", ""),
            },
            attempts=2,
        )
        merged = {**short_lived, **long_lived}
        token = self.token_from_payload(merged)
        return token, await self.fetch_profile(token)

    async def fetch_profile(self, token: TokenBundle) -> AccountProfile:
        payload = await self.graph(
            "GET",
            "/me",
            token=token,
            params={"fields": "id,username,name,threads_profile_picture_url"},
        )
        username = str(payload.get("username") or payload.get("id"))
        return AccountProfile(
            external_id=str(payload["id"]),
            handle=username,
            display_name=str(payload.get("name") or username),
            avatar_url=payload.get("threads_profile_picture_url"),
            profile_url=f"https://www.threads.net/@{username}",
            extra={},
        )

    async def quota(self, token: TokenBundle, account_external_id: str) -> QuotaSnapshot:
        fallback = self.manifest.limits.daily_publish or 250
        try:
            payload = await self.graph(
                "GET",
                f"/{account_external_id}/threads_publishing_limit",
                token=token,
                params={"fields": "quota_usage,config"},
            )
        except PlatformError:
            return QuotaSnapshot(
                bucket="daily_publish",
                used=0,
                quota=fallback,
                detail={"source": "fallback"},
            )

        entries = payload.get("data") or [{}]
        entry = entries[0] if entries else {}
        config = entry.get("config") or {}
        return QuotaSnapshot(
            bucket="daily_publish",
            used=int(entry.get("quota_usage") or 0),
            quota=int(config.get("quota_total") or fallback),
            resets_at=datetime.now(UTC) + timedelta(hours=24),
            detail={"source": "threads_publishing_limit", "config": config},
        )

    async def publish(self, token: TokenBundle, job: PublishJob) -> PublishResult:
        self.require_public_urls(job)
        account_id = job.account_external_id or (await self.fetch_profile(token)).external_id

        data: dict[str, Any] = {"text": job.body}
        if not job.media:
            data["media_type"] = "TEXT"
        elif len(job.media) == 1:
            item = job.media[0]
            data["media_type"] = "VIDEO" if item.kind == "video" else "IMAGE"
            data["video_url" if item.kind == "video" else "image_url"] = item.public_url
            if item.alt_text:
                data["alt_text"] = item.alt_text
        else:
            return await self._publish_carousel(token, job, account_id)

        if job.options.get("reply_control"):
            data["reply_control"] = job.options["reply_control"]

        container = await self.graph("POST", f"/{account_id}/threads", token=token, data=data)
        container_id = str(container["id"])

        if job.media:
            await self.poll_container(token, container_id)

        return await self._finalise(token, account_id, container_id)

    async def _publish_carousel(
        self, token: TokenBundle, job: PublishJob, account_id: str
    ) -> PublishResult:
        child_ids: list[str] = []
        for item in job.media[: self.manifest.media.carousel_max or 10]:
            child = await self.graph(
                "POST",
                f"/{account_id}/threads",
                token=token,
                data={
                    "media_type": "VIDEO" if item.kind == "video" else "IMAGE",
                    ("video_url" if item.kind == "video" else "image_url"): item.public_url,
                    "is_carousel_item": "true",
                },
            )
            child_ids.append(str(child["id"]))

        for child_id in child_ids:
            await self.poll_container(token, child_id)

        parent = await self.graph(
            "POST",
            f"/{account_id}/threads",
            token=token,
            data={
                "media_type": "CAROUSEL",
                "children": ",".join(child_ids),
                "text": job.body,
            },
        )
        return await self._finalise(token, account_id, str(parent["id"]))

    async def _finalise(
        self, token: TokenBundle, account_id: str, container_id: str
    ) -> PublishResult:
        published = await self.graph(
            "POST",
            f"/{account_id}/threads_publish",
            token=token,
            data={"creation_id": container_id},
        )
        post_id = published.get("id")
        if not post_id:
            raise PlatformError(
                "Threads returned no post id",
                error_class=ErrorClass.UNKNOWN,
                code="missing_post_id",
                response=published,
            )

        detail = await self.graph(
            "GET", f"/{post_id}", token=token, params={"fields": "id,permalink,timestamp"}
        )
        return PublishResult(
            external_post_id=str(post_id),
            permalink=detail.get("permalink"),
            published_at=datetime.now(UTC),
            units_consumed=1,
            raw=detail,
        )

    async def fetch_post_metrics(self, token: TokenBundle, external_post_id: str) -> MetricSample:
        payload = await self.graph(
            "GET",
            f"/{external_post_id}/insights",
            token=token,
            params={"metric": POST_METRICS},
        )
        values: dict[str, int] = {}
        for entry in payload.get("data", []) or []:
            name = str(entry.get("name") or "")
            value = entry.get("values") or [{}]
            raw = value[-1].get("value", 0) if value else 0
            values[name] = int(raw) if isinstance(raw, int | float) else 0

        views = values.get("views", 0)
        return MetricSample(
            captured_at=datetime.now(UTC),
            impressions=views,
            reach=views,
            likes=values.get("likes", 0),
            comments=values.get("replies", 0),
            shares=values.get("reposts", 0) + values.get("shares", 0),
            saves=0,
            clicks=values.get("quotes", 0),
            raw=payload,
        )

    async def fetch_account_metrics(
        self, token: TokenBundle, account_external_id: str
    ) -> AccountMetricSample:
        payload = await self.graph(
            "GET",
            f"/{account_external_id}/threads_insights",
            token=token,
            params={"metric": "views,likes,replies,followers_count"},
        )
        values: dict[str, int] = {}
        for entry in payload.get("data", []) or []:
            name = str(entry.get("name") or "")
            if "total_value" in entry:
                values[name] = int((entry.get("total_value") or {}).get("value") or 0)
            else:
                series = entry.get("values") or [{}]
                values[name] = int(series[-1].get("value") or 0)

        return AccountMetricSample(
            captured_at=datetime.now(UTC),
            followers=values.get("followers_count", 0),
            impressions=values.get("views", 0),
            reach=values.get("views", 0),
            raw=payload,
        )

    async def fetch_conversations(
        self, token: TokenBundle, account_external_id: str, cursor: str | None = None
    ) -> ConversationPage:
        params: dict[str, Any] = {
            "fields": "id,text,username,timestamp,replied_to,root_post",
            "limit": 25,
        }
        if cursor:
            params["after"] = cursor

        payload = await self.graph(
            "GET", f"/{account_external_id}/replies", token=token, params=params
        )

        threads: list[ConversationThread] = []
        for entry in payload.get("data", []) or []:
            sent_at = _parse_time(entry.get("timestamp")) or datetime.now(UTC)
            threads.append(
                ConversationThread(
                    kind="comment",
                    external_thread_id=str(entry["id"]),
                    participant_external_id=str(entry.get("username") or "unknown"),
                    participant_handle=entry.get("username"),
                    participant_name=entry.get("username"),
                    messages=[
                        InboundMessage(
                            external_id=str(entry["id"]),
                            body=str(entry.get("text") or ""),
                            sent_at=sent_at,
                            from_participant=True,
                            raw=entry,
                        )
                    ],
                    post_external_id=str((entry.get("root_post") or {}).get("id") or "") or None,
                    window_expires_at=None,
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
            raise PlatformError(
                "Threads has no direct message API",
                error_class=ErrorClass.VALIDATION_FAILED,
                code="dm_unsupported",
            )
        profile = await self.fetch_profile(token)
        container = await self.graph(
            "POST",
            f"/{profile.external_id}/threads",
            token=token,
            data={
                "media_type": "TEXT",
                "text": body,
                "reply_to_id": thread.external_thread_id,
            },
        )
        published = await self.graph(
            "POST",
            f"/{profile.external_id}/threads_publish",
            token=token,
            data={"creation_id": str(container["id"])},
        )
        return SendResult(external_id=str(published.get("id") or ""), raw=published)

    async def apply_moderation(
        self, token: TokenBundle, *, external_comment_id: str, action: str
    ) -> None:
        if action in {"hide", "unhide"}:
            await self.graph(
                "POST",
                f"/{external_comment_id}/manage_reply",
                token=token,
                data={"hide": "true" if action == "hide" else "false"},
            )


def _parse_time(raw: Any) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
