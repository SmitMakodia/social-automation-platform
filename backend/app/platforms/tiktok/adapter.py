from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from app.models.enums import ErrorClass, Platform
from app.platforms.base import (
    AccountMetricSample,
    AccountProfile,
    ConversationPage,
    MetricSample,
    PlatformError,
    PublishJob,
    PublishResult,
    QuotaSnapshot,
    TokenBundle,
)
from app.platforms.live_base import LiveAdapter, OAuthSpec, read_asset_bytes

API_BASE = "https://open.tiktokapis.com/v2"
CHUNK_BYTES = 10 * 1024 * 1024
MIN_CHUNK = 5 * 1024 * 1024


class TikTokAdapter(LiveAdapter):
    platform = Platform.TIKTOK
    api_base = API_BASE
    oauth = OAuthSpec(
        authorize_url="https://www.tiktok.com/v2/auth/authorize/",
        token_url="https://open.tiktokapis.com/v2/oauth/token/",
        scope_separator=",",
        uses_pkce=True,
        client_auth="body",
    )

    @property
    def is_audited(self) -> bool:
        return bool(self.credentials.extra.get("audited"))

    def _token_form(self, **fields: str) -> dict[str, str]:
        credentials = self.require_credentials()
        form = {key: value for key, value in fields.items() if value}
        form["client_key"] = credentials.client_id
        form["client_secret"] = credentials.client_secret
        return form

    def authorize_url(self, *, state: str, code_challenge: str | None = None) -> str:
        credentials = self.require_credentials()
        if not code_challenge:
            raise PlatformError(
                "TikTok requires PKCE and no code challenge was supplied",
                error_class=ErrorClass.VALIDATION_FAILED,
                code="pkce_required",
            )
        from urllib.parse import urlencode

        params = {
            "client_key": credentials.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "state": state,
            "scope": ",".join(self.manifest.scopes),
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        return f"{self.oauth.authorize_url}?{urlencode(params)}"

    def token_from_payload(
        self, payload: dict[str, Any], *, previous: TokenBundle | None = None
    ) -> TokenBundle:
        inner = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        return super().token_from_payload(inner or payload, previous=previous)

    async def fetch_profile(self, token: TokenBundle) -> AccountProfile:
        payload = await self.http.request(
            "GET",
            "/user/info/",
            token=token.access_token,
            params={"fields": "open_id,union_id,avatar_url,display_name,username"},
            attempts=2,
        )
        user = ((payload.get("data") or {}).get("user")) or {}
        open_id = str(user.get("open_id") or "")
        if not open_id:
            raise PlatformError(
                "TikTok returned no user record",
                error_class=ErrorClass.PERMISSION_DENIED,
                code="no_user",
                response=payload,
            )
        username = str(user.get("username") or user.get("display_name") or open_id)
        return AccountProfile(
            external_id=open_id,
            handle=username,
            display_name=str(user.get("display_name") or username),
            avatar_url=user.get("avatar_url"),
            profile_url=f"https://www.tiktok.com/@{username}",
            extra={"union_id": user.get("union_id")},
        )

    async def creator_info(self, token: TokenBundle) -> dict[str, Any]:
        payload = await self.http.request(
            "POST",
            "/post/publish/creator_info/query/",
            token=token.access_token,
            headers={"content-type": "application/json; charset=UTF-8"},
            attempts=2,
        )
        return (payload.get("data") or {}) if isinstance(payload, dict) else {}

    async def quota(self, token: TokenBundle, account_external_id: str) -> QuotaSnapshot:
        fallback = self.manifest.limits.daily_publish
        try:
            info = await self.creator_info(token)
        except PlatformError:
            return QuotaSnapshot(bucket="daily_publish", used=0, quota=fallback)

        remaining = info.get("max_video_post_duration_sec")
        return QuotaSnapshot(
            bucket="daily_publish",
            used=0,
            quota=fallback,
            detail={
                "privacy_level_options": info.get("privacy_level_options") or [],
                "comment_disabled": info.get("comment_disabled"),
                "duet_disabled": info.get("duet_disabled"),
                "stitch_disabled": info.get("stitch_disabled"),
                "max_video_post_duration_sec": remaining,
                "creator_nickname": info.get("creator_nickname"),
            },
        )

    async def publish(self, token: TokenBundle, job: PublishJob) -> PublishResult:
        self.require_media(job)
        videos = [item for item in job.media if item.kind == "video"]
        if not videos:
            raise PlatformError(
                "TikTok publishes video only",
                error_class=ErrorClass.VALIDATION_FAILED,
                code="video_required",
            )

        info = await self.creator_info(token)
        allowed = [str(level) for level in (info.get("privacy_level_options") or [])]
        privacy = str(self.require_option(job, "privacy_level"))

        if allowed and privacy not in allowed:
            raise PlatformError(
                f"This creator cannot post with {privacy}. TikTok returned "
                f"{', '.join(allowed)} as the only permitted levels, which is what the "
                "composer must offer.",
                error_class=ErrorClass.VALIDATION_FAILED,
                code="privacy_level_not_allowed",
                response={"privacy_level_options": allowed},
            )

        video = videos[0]
        duration_cap = info.get("max_video_post_duration_sec")
        if duration_cap and video.duration_ms and video.duration_ms / 1000 > float(duration_cap):
            raise PlatformError(
                f"The video is longer than this creator's {duration_cap}s limit",
                error_class=ErrorClass.VALIDATION_FAILED,
                code="video_too_long",
            )

        variant = (job.variant or "direct_post").lower()
        is_draft = variant in {"draft", "inbox"}

        if not self.is_audited and not is_draft and privacy != "SELF_ONLY":
            raise PlatformError(
                "This TikTok client has not passed the content posting audit, so a direct post "
                "can only be SELF_ONLY. Publish to the creator inbox as a draft instead, or set "
                "TIKTOK_CLIENT_AUDITED=true once the audit is approved.",
                error_class=ErrorClass.PERMISSION_DENIED,
                code="audit_required",
                response={"requested_privacy": privacy, "audited": False},
            )

        post_info: dict[str, Any] = {
            "title": job.body[: self.manifest.text.max_chars or 2200],
            "privacy_level": privacy,
            "disable_comment": bool(job.options.get("disable_comment", False)),
            "disable_duet": bool(job.options.get("disable_duet", False)),
            "disable_stitch": bool(job.options.get("disable_stitch", False)),
        }
        if job.options.get("brand_content_toggle"):
            post_info["brand_content_toggle"] = True
        if job.options.get("brand_organic_toggle"):
            post_info["brand_organic_toggle"] = True

        source_info = await self._source_info(video)
        body: dict[str, Any] = {"source_info": source_info}
        if not is_draft:
            body["post_info"] = post_info

        endpoint = (
            "/post/publish/inbox/video/init/" if is_draft else "/post/publish/video/init/"
        )
        init = await self.http.request(
            "POST",
            endpoint,
            token=token.access_token,
            json=body,
            headers={"content-type": "application/json; charset=UTF-8"},
            attempts=1,
        )
        data = init.get("data") or {}
        publish_id = data.get("publish_id")
        if not publish_id:
            raise PlatformError(
                "TikTok did not return a publish id",
                error_class=ErrorClass.UNKNOWN,
                code="publish_init_failed",
                response=init,
            )

        if source_info.get("source") == "FILE_UPLOAD":
            await self._upload_file(token, video, data)

        status = await self._await_publish(token, str(publish_id))
        post_ids = status.get("publicaly_available_post_id") or status.get(
            "publicly_available_post_id"
        )
        external_id = str(post_ids[0]) if isinstance(post_ids, list) and post_ids else str(publish_id)

        return PublishResult(
            external_post_id=external_id,
            permalink=(
                f"https://www.tiktok.com/@{job.options.get('handle', 'me')}/video/{external_id}"
                if external_id != str(publish_id)
                else None
            ),
            published_at=datetime.now(UTC),
            units_consumed=1,
            raw={"publish_id": publish_id, "status": status, "draft": is_draft},
        )

    async def _source_info(self, video: Any) -> dict[str, Any]:
        if video.public_url and str(video.public_url).startswith("https://"):
            return {"source": "PULL_FROM_URL", "video_url": video.public_url}
        size = int(video.byte_size or 0)
        chunk = min(max(MIN_CHUNK, CHUNK_BYTES), size) if size else CHUNK_BYTES
        total_chunks = max(1, -(-size // chunk)) if size else 1
        return {
            "source": "FILE_UPLOAD",
            "video_size": size,
            "chunk_size": chunk if size > chunk else size,
            "total_chunk_count": total_chunks,
        }

    async def _upload_file(self, token: TokenBundle, video: Any, data: dict[str, Any]) -> None:
        upload_url = data.get("upload_url")
        if not upload_url:
            raise PlatformError(
                "TikTok returned no upload URL for a file upload",
                error_class=ErrorClass.UNKNOWN,
                code="upload_url_missing",
                response=data,
            )
        payload = await read_asset_bytes(self.http, video)
        total = len(payload)
        chunk = min(max(MIN_CHUNK, CHUNK_BYTES), total)

        for start in range(0, total, chunk):
            end = min(start + chunk, total) - 1
            await self.http.send_bytes(
                "PUT",
                str(upload_url),
                payload[start : end + 1],
                headers={
                    "content-type": video.mime_type or "video/mp4",
                    "content-range": f"bytes {start}-{end}/{total}",
                },
            )

    async def _await_publish(self, token: TokenBundle, publish_id: str) -> dict[str, Any]:
        spec = self.manifest.publish
        interval = max(2, spec.poll_interval_s)
        waited = 0
        last: dict[str, Any] = {}

        while waited <= spec.poll_timeout_s:
            payload = await self.http.request(
                "POST",
                "/post/publish/status/fetch/",
                token=token.access_token,
                json={"publish_id": publish_id},
                headers={"content-type": "application/json; charset=UTF-8"},
                attempts=2,
            )
            last = payload.get("data") or {}
            status = str(last.get("status") or "").upper()

            if status in {"PUBLISH_COMPLETE", "SEND_TO_USER_INBOX"}:
                return last
            if status == "FAILED":
                raise PlatformError(
                    f"TikTok rejected the upload: {last.get('fail_reason') or 'unknown reason'}",
                    error_class=ErrorClass.VALIDATION_FAILED,
                    code="publish_failed",
                    response=last,
                )

            await asyncio.sleep(interval)
            waited += interval

        raise PlatformError(
            "TikTok did not finish publishing within the timeout",
            error_class=ErrorClass.MEDIA_PROCESSING,
            code="publish_timeout",
            retry_after_seconds=interval * 4,
            response=last,
        )

    async def fetch_post_metrics(self, token: TokenBundle, external_post_id: str) -> MetricSample:
        payload = await self.http.request(
            "POST",
            "/video/query/",
            token=token.access_token,
            params={"fields": "id,like_count,comment_count,share_count,view_count"},
            json={"filters": {"video_ids": [external_post_id]}},
            headers={"content-type": "application/json; charset=UTF-8"},
            attempts=2,
        )
        videos = ((payload.get("data") or {}).get("videos")) or []
        video = videos[0] if videos else {}
        views = int(video.get("view_count") or 0)

        return MetricSample(
            captured_at=datetime.now(UTC),
            impressions=views,
            reach=views,
            likes=int(video.get("like_count") or 0),
            comments=int(video.get("comment_count") or 0),
            shares=int(video.get("share_count") or 0),
            video_views=views,
            raw=payload,
        )

    async def fetch_account_metrics(
        self, token: TokenBundle, account_external_id: str
    ) -> AccountMetricSample:
        payload = await self.http.request(
            "GET",
            "/user/info/",
            token=token.access_token,
            params={"fields": "follower_count,following_count,likes_count,video_count"},
            attempts=2,
        )
        user = ((payload.get("data") or {}).get("user")) or {}
        return AccountMetricSample(
            captured_at=datetime.now(UTC),
            followers=int(user.get("follower_count") or 0),
            following=int(user.get("following_count") or 0),
            raw=payload,
        )

    async def fetch_conversations(
        self, token: TokenBundle, account_external_id: str, cursor: str | None = None
    ) -> ConversationPage:
        return ConversationPage(threads=[])
