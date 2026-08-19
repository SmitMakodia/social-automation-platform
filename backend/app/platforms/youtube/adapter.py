from __future__ import annotations

from datetime import UTC, datetime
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
    QuotaSnapshot,
    SendResult,
    TokenBundle,
)
from app.platforms.live_base import LiveAdapter, OAuthSpec, read_asset_bytes

API_BASE = "https://www.googleapis.com/youtube/v3"
UPLOAD_BASE = "https://www.googleapis.com/upload/youtube/v3"

QUOTA_COSTS = {"videos.insert": 100, "videos.list": 1, "commentThreads.list": 1}


class YouTubeAdapter(LiveAdapter):
    platform = Platform.YOUTUBE
    api_base = API_BASE
    oauth = OAuthSpec(
        authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
        token_url="https://oauth2.googleapis.com/token",
        scope_separator=" ",
        client_auth="body",
        extra_authorize_params=(("access_type", "offline"), ("prompt", "consent")),
    )

    async def fetch_profile(self, token: TokenBundle) -> AccountProfile:
        payload = await self.http.request(
            "GET",
            "/channels",
            token=token.access_token,
            params={"part": "snippet,statistics", "mine": "true"},
            attempts=2,
        )
        items = payload.get("items") or []
        if not items:
            raise PlatformError(
                "This Google account has no YouTube channel. Create one before connecting.",
                error_class=ErrorClass.PERMISSION_DENIED,
                code="no_channel",
                response=payload,
            )
        channel = items[0]
        snippet = channel.get("snippet") or {}
        handle = str(snippet.get("customUrl") or snippet.get("title") or "").lstrip("@")
        return AccountProfile(
            external_id=str(channel["id"]),
            handle=handle or str(channel["id"]),
            display_name=str(snippet.get("title") or handle),
            avatar_url=((snippet.get("thumbnails") or {}).get("default") or {}).get("url"),
            profile_url=f"https://www.youtube.com/channel/{channel['id']}",
            extra={"statistics": channel.get("statistics") or {}},
        )

    async def list_targets(self, token: TokenBundle) -> list[PublishTarget]:
        profile = await self.fetch_profile(token)
        return [
            PublishTarget(
                kind="channel",
                external_id=profile.external_id,
                name=profile.display_name,
                is_default=True,
                metadata={"profile_url": profile.profile_url},
            )
        ]

    async def quota(self, token: TokenBundle, account_external_id: str) -> QuotaSnapshot:
        cost = self.manifest.cost
        return QuotaSnapshot(
            bucket="quota_units",
            used=0,
            quota=cost.daily_quota_units or 10_000,
            detail={
                "units_per_publish": cost.quota_units_per_publish or QUOTA_COSTS["videos.insert"],
                "note": "Units are tracked per Google Cloud project in the api_usage_ledger. "
                "Since June 2026 videos.insert also bills to its own daily call bucket.",
            },
        )

    async def publish(self, token: TokenBundle, job: PublishJob) -> PublishResult:
        self.require_media(job)
        videos = [item for item in job.media if item.kind == "video"]
        if not videos:
            raise PlatformError(
                "YouTube publishes video only",
                error_class=ErrorClass.VALIDATION_FAILED,
                code="video_required",
            )

        video = videos[0]
        privacy = str(job.options.get("privacy_status") or "private").lower()
        made_for_kids = job.options.get("made_for_kids")
        if "made_for_kids" not in job.options or made_for_kids is None:
            raise PlatformError(
                "YouTube requires an explicit made for kids declaration on every upload",
                error_class=ErrorClass.VALIDATION_FAILED,
                code="missing_made_for_kids",
            )

        title = str(job.options.get("title") or job.body[:100] or "Untitled")
        metadata: dict[str, Any] = {
            "snippet": {
                "title": title[: self.manifest.text.title_max_chars or 100],
                "description": job.body[:5000],
                "categoryId": str(job.options.get("category_id") or "22"),
            },
            "status": {
                "privacyStatus": privacy,
                "selfDeclaredMadeForKids": bool(made_for_kids),
                "embeddable": bool(job.options.get("embeddable", True)),
            },
        }
        tags = job.options.get("tags")
        if isinstance(tags, list) and tags:
            metadata["snippet"]["tags"] = [str(tag)[:100] for tag in tags[:30]]

        payload = await read_asset_bytes(self.http, video)

        session = await self.http.send_bytes(
            "POST",
            f"{UPLOAD_BASE}/videos?uploadType=resumable&part=snippet,status",
            _json_bytes(metadata),
            token=token.access_token,
            headers={
                "content-type": "application/json; charset=UTF-8",
                "x-upload-content-length": str(len(payload)),
                "x-upload-content-type": video.mime_type or "video/*",
            },
        )
        upload_url = (session.get("headers") or {}).get("location")
        if not upload_url:
            raise PlatformError(
                "YouTube did not return a resumable upload URL",
                error_class=ErrorClass.UNKNOWN,
                code="upload_init_failed",
                response=session,
            )

        uploaded = await self.http.send_bytes(
            "PUT",
            str(upload_url),
            payload,
            headers={
                "content-type": video.mime_type or "video/*",
                "content-length": str(len(payload)),
            },
            expect_json=True,
        )

        video_id = uploaded.get("id")
        if not video_id:
            raise PlatformError(
                "YouTube finished the upload but returned no video id",
                error_class=ErrorClass.UNKNOWN,
                code="missing_video_id",
                response=uploaded,
            )

        return PublishResult(
            external_post_id=str(video_id),
            permalink=f"https://www.youtube.com/watch?v={video_id}",
            published_at=datetime.now(UTC),
            units_consumed=self.manifest.cost.quota_units_per_publish
            or QUOTA_COSTS["videos.insert"],
            raw=uploaded,
        )

    async def fetch_post_metrics(self, token: TokenBundle, external_post_id: str) -> MetricSample:
        payload = await self.http.request(
            "GET",
            "/videos",
            token=token.access_token,
            params={"part": "statistics", "id": external_post_id},
            attempts=2,
        )
        items = payload.get("items") or []
        stats = (items[0].get("statistics") if items else {}) or {}
        views = int(stats.get("viewCount") or 0)

        return MetricSample(
            captured_at=datetime.now(UTC),
            impressions=views,
            reach=views,
            likes=int(stats.get("likeCount") or 0),
            comments=int(stats.get("commentCount") or 0),
            shares=0,
            saves=int(stats.get("favoriteCount") or 0),
            clicks=0,
            video_views=views,
            watch_time_ms=0,
            raw=payload,
        )

    async def fetch_account_metrics(
        self, token: TokenBundle, account_external_id: str
    ) -> AccountMetricSample:
        payload = await self.http.request(
            "GET",
            "/channels",
            token=token.access_token,
            params={"part": "statistics", "id": account_external_id},
            attempts=2,
        )
        items = payload.get("items") or []
        stats = (items[0].get("statistics") if items else {}) or {}
        return AccountMetricSample(
            captured_at=datetime.now(UTC),
            followers=int(stats.get("subscriberCount") or 0),
            impressions=int(stats.get("viewCount") or 0),
            reach=int(stats.get("viewCount") or 0),
            raw=payload,
        )

    async def fetch_conversations(
        self, token: TokenBundle, account_external_id: str, cursor: str | None = None
    ) -> ConversationPage:
        params: dict[str, Any] = {
            "part": "snippet",
            "allThreadsRelatedToChannelId": account_external_id,
            "maxResults": 25,
            "order": "time",
        }
        if cursor:
            params["pageToken"] = cursor

        try:
            payload = await self.http.request(
                "GET", "/commentThreads", token=token.access_token, params=params, attempts=2
            )
        except PlatformError as exc:
            if exc.error_class is ErrorClass.RATE_LIMITED:
                raise
            return ConversationPage(threads=[])

        threads: list[ConversationThread] = []
        for entry in payload.get("items", []) or []:
            top = (
                ((entry.get("snippet") or {}).get("topLevelComment") or {}).get("snippet")
            ) or {}
            comment_id = str(
                ((entry.get("snippet") or {}).get("topLevelComment") or {}).get("id")
                or entry.get("id")
            )
            sent_at = _parse_time(top.get("publishedAt")) or datetime.now(UTC)
            threads.append(
                ConversationThread(
                    kind="comment",
                    external_thread_id=comment_id,
                    participant_external_id=str(
                        (top.get("authorChannelId") or {}).get("value") or "unknown"
                    ),
                    participant_handle=top.get("authorDisplayName"),
                    participant_name=top.get("authorDisplayName"),
                    messages=[
                        InboundMessage(
                            external_id=comment_id,
                            body=str(top.get("textOriginal") or top.get("textDisplay") or ""),
                            sent_at=sent_at,
                            from_participant=True,
                            raw=top,
                        )
                    ],
                    post_external_id=str((entry.get("snippet") or {}).get("videoId") or "") or None,
                    raw=entry,
                )
            )

        return ConversationPage(threads=threads, next_cursor=payload.get("nextPageToken"))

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
                "YouTube has no direct message API",
                error_class=ErrorClass.VALIDATION_FAILED,
                code="dm_unsupported",
            )
        payload = await self.http.request(
            "POST",
            "/comments",
            token=token.access_token,
            params={"part": "snippet"},
            json={
                "snippet": {
                    "parentId": thread.external_thread_id,
                    "textOriginal": body,
                }
            },
            headers={"content-type": "application/json"},
            attempts=1,
        )
        return SendResult(external_id=str(payload.get("id") or ""), raw=payload)

    async def apply_moderation(
        self, token: TokenBundle, *, external_comment_id: str, action: str
    ) -> None:
        if action == "delete":
            await self.http.request(
                "DELETE",
                "/comments",
                token=token.access_token,
                params={"id": external_comment_id},
                expect_json=False,
                attempts=1,
            )
            return
        if action in {"hide", "unhide"}:
            await self.http.request(
                "POST",
                "/comments/setModerationStatus",
                token=token.access_token,
                params={
                    "id": external_comment_id,
                    "moderationStatus": "rejected" if action == "hide" else "published",
                },
                expect_json=False,
                attempts=1,
            )


def _json_bytes(payload: dict[str, Any]) -> bytes:
    import json

    return json.dumps(payload).encode("utf-8")


def _parse_time(raw: Any) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
