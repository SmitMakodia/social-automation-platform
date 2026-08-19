from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.core.config import settings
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
    PublishTarget,
    SendResult,
    TokenBundle,
)
from app.platforms.live_base import LiveAdapter, OAuthSpec, read_asset_bytes

API_BASE = "https://api.linkedin.com"
REST = "/rest"


class LinkedInAdapter(LiveAdapter):
    platform = Platform.LINKEDIN
    api_base = API_BASE
    oauth = OAuthSpec(
        authorize_url="https://www.linkedin.com/oauth/v2/authorization",
        token_url="https://www.linkedin.com/oauth/v2/accessToken",
        scope_separator=" ",
        client_auth="body",
    )

    def static_headers(self) -> dict[str, str]:
        return {
            "linkedin-version": settings.linkedin_api_version,
            "x-restli-protocol-version": "2.0.0",
        }

    async def fetch_profile(self, token: TokenBundle) -> AccountProfile:
        payload = await self.http.request(
            "GET", "/v2/userinfo", token=token.access_token, attempts=2
        )
        member_id = str(payload.get("sub") or "")
        if not member_id:
            raise PlatformError(
                "LinkedIn returned no member id. The openid and profile scopes are required.",
                error_class=ErrorClass.PERMISSION_DENIED,
                code="no_member_id",
                response=payload,
            )
        name = str(payload.get("name") or "LinkedIn member")
        return AccountProfile(
            external_id=member_id,
            handle=str(payload.get("email") or name).split("@")[0].lower().replace(" ", "."),
            display_name=name,
            avatar_url=payload.get("picture"),
            profile_url="https://www.linkedin.com/in/me/",
            extra={"urn": f"urn:li:person:{member_id}"},
        )

    async def list_targets(self, token: TokenBundle) -> list[PublishTarget]:
        profile = await self.fetch_profile(token)
        targets = [
            PublishTarget(
                kind="author",
                external_id=f"urn:li:person:{profile.external_id}",
                name=profile.display_name,
                is_default=True,
                metadata={"author_type": "person"},
            )
        ]

        try:
            payload = await self.http.request(
                "GET",
                f"{REST}/organizationAcls",
                token=token.access_token,
                params={"q": "roleAssignee", "role": "ADMINISTRATOR", "state": "APPROVED"},
                attempts=2,
            )
        except PlatformError:
            return targets

        organisation_urns = [
            str(entry.get("organization"))
            for entry in payload.get("elements", []) or []
            if entry.get("organization")
        ]

        for urn in organisation_urns:
            name = urn.rsplit(":", 1)[-1]
            try:
                detail = await self.http.request(
                    "GET",
                    f"{REST}/organizations/{name}",
                    token=token.access_token,
                    attempts=2,
                )
                name = str(detail.get("localizedName") or name)
            except PlatformError:
                pass
            targets.append(
                PublishTarget(
                    kind="author",
                    external_id=urn,
                    name=name,
                    is_default=False,
                    metadata={"author_type": "organization"},
                )
            )

        return targets

    async def publish(self, token: TokenBundle, job: PublishJob) -> PublishResult:
        author = self.require_target(job)
        visibility = str(job.options.get("visibility") or "PUBLIC").upper()

        content: dict[str, Any] = {}
        if job.media:
            content = await self._build_content(token, job, author)

        payload: dict[str, Any] = {
            "author": author,
            "commentary": job.body,
            "visibility": visibility,
            "distribution": {
                "feedDistribution": "MAIN_FEED",
                "targetEntities": [],
                "thirdPartyDistributionChannels": [],
            },
            "lifecycleState": "PUBLISHED",
            "isReshareDisabledByAuthor": bool(job.options.get("disable_reshare", False)),
        }
        if content:
            payload["content"] = content

        headers = {"content-type": "application/json"}
        if job.idempotency_key:
            headers["x-restli-request-id"] = str(job.idempotency_key)

        response = await self.http.request(
            "POST",
            f"{REST}/posts",
            token=token.access_token,
            json=payload,
            headers=headers,
            expect_json=False,
            attempts=1,
        )

        post_urn = self._post_urn(response)
        return PublishResult(
            external_post_id=post_urn,
            permalink=f"https://www.linkedin.com/feed/update/{post_urn}/",
            published_at=datetime.now(UTC),
            units_consumed=1,
            raw={"response": response},
        )

    def _post_urn(self, response: dict[str, Any]) -> str:
        header = response.get("x-restli-id") or response.get("x-linkedin-id")
        if header:
            return str(header)
        text = str(response.get("text") or "")
        if "urn:li:share" in text or "urn:li:ugcPost" in text:
            start = text.find("urn:li:")
            return text[start : text.find('"', start)] if start >= 0 else text[:120]
        raise PlatformError(
            "LinkedIn accepted the post but returned no id header",
            error_class=ErrorClass.UNKNOWN,
            code="missing_post_urn",
            response=response,
        )

    async def _build_content(
        self, token: TokenBundle, job: PublishJob, author: str
    ) -> dict[str, Any]:
        images = [item for item in job.media if item.kind == "image"]
        videos = [item for item in job.media if item.kind == "video"]

        if videos:
            urn = await self._upload(token, videos[0], author, kind="video")
            return {"media": {"id": urn, "title": job.options.get("title") or "Video"}}

        if len(images) == 1:
            urn = await self._upload(token, images[0], author, kind="image")
            return {"media": {"id": urn, "altText": images[0].alt_text or ""}}

        urns = [await self._upload(token, item, author, kind="image") for item in images]
        return {
            "multiImage": {
                "images": [{"id": urn, "altText": ""} for urn in urns],
            }
        }

    async def _upload(
        self, token: TokenBundle, item: MediaRef, author: str, *, kind: str
    ) -> str:
        endpoint = "images" if kind == "image" else "videos"
        registered = await self.http.request(
            "POST",
            f"{REST}/{endpoint}?action=initializeUpload",
            token=token.access_token,
            json={"initializeUploadRequest": {"owner": author}},
            headers={"content-type": "application/json"},
            attempts=2,
        )
        value = registered.get("value") or {}
        upload_url = value.get("uploadUrl") or value.get("uploadUrlExpiresAt")
        urn = value.get(endpoint[:-1]) or value.get("image") or value.get("video")

        if not upload_url or not urn:
            raise PlatformError(
                f"LinkedIn did not return an upload URL for the {kind}",
                error_class=ErrorClass.UNKNOWN,
                code="upload_init_failed",
                response=registered,
            )

        payload = await read_asset_bytes(self.http, item)
        await self.http.send_bytes(
            "PUT",
            str(upload_url),
            payload,
            headers={"content-type": item.mime_type or "application/octet-stream"},
        )
        return str(urn)

    async def fetch_post_metrics(self, token: TokenBundle, external_post_id: str) -> MetricSample:
        try:
            payload = await self.http.request(
                "GET",
                f"{REST}/socialActions/{external_post_id}",
                token=token.access_token,
                attempts=2,
            )
        except PlatformError as exc:
            if exc.error_class in {ErrorClass.VALIDATION_FAILED, ErrorClass.PERMISSION_DENIED}:
                return MetricSample(captured_at=datetime.now(UTC), raw={"unavailable": exc.message})
            raise

        likes = int((payload.get("likesSummary") or {}).get("totalLikes") or 0)
        comments = int((payload.get("commentsSummary") or {}).get("totalFirstLevelComments") or 0)

        impressions = 0
        reach = 0
        try:
            stats = await self.http.request(
                "GET",
                f"{REST}/organizationalEntityShareStatistics",
                token=token.access_token,
                params={"q": "organizationalEntity", "shares": f"List({external_post_id})"},
                attempts=1,
            )
            elements = stats.get("elements") or []
            if elements:
                totals = (elements[0] or {}).get("totalShareStatistics") or {}
                impressions = int(totals.get("impressionCount") or 0)
                reach = int(totals.get("uniqueImpressionsCount") or impressions)
        except PlatformError:
            pass

        return MetricSample(
            captured_at=datetime.now(UTC),
            impressions=max(impressions, reach),
            reach=reach,
            likes=likes,
            comments=comments,
            shares=0,
            clicks=0,
            raw=payload,
        )

    async def fetch_account_metrics(
        self, token: TokenBundle, account_external_id: str
    ) -> AccountMetricSample:
        if not account_external_id.startswith("urn:li:organization"):
            return AccountMetricSample(
                captured_at=datetime.now(UTC),
                raw={"unavailable": "Follower statistics exist only for organizations"},
            )

        payload = await self.http.request(
            "GET",
            f"{REST}/networkSizes/{account_external_id}",
            token=token.access_token,
            params={"edgeType": "COMPANY_FOLLOWED_BY_MEMBER"},
            attempts=2,
        )
        return AccountMetricSample(
            captured_at=datetime.now(UTC),
            followers=int(payload.get("firstDegreeSize") or 0),
            raw=payload,
        )

    async def fetch_conversations(
        self, token: TokenBundle, account_external_id: str, cursor: str | None = None
    ) -> ConversationPage:
        params: dict[str, Any] = {"q": "post", "post": account_external_id, "count": 25}
        if cursor:
            params["start"] = cursor

        try:
            payload = await self.http.request(
                "GET",
                f"{REST}/socialActions/{account_external_id}/comments",
                token=token.access_token,
                params=params,
                attempts=2,
            )
        except PlatformError:
            return ConversationPage(threads=[])

        threads: list[ConversationThread] = []
        for entry in payload.get("elements", []) or []:
            actor = str(entry.get("actor") or "unknown")
            message = ((entry.get("message") or {}).get("text")) or ""
            created = entry.get("created") or {}
            sent_at = _epoch(created.get("time"))
            threads.append(
                ConversationThread(
                    kind="comment",
                    external_thread_id=str(entry.get("$URN") or entry.get("id") or actor),
                    participant_external_id=actor,
                    participant_handle=actor.rsplit(":", 1)[-1],
                    participant_name=None,
                    messages=[
                        InboundMessage(
                            external_id=str(entry.get("$URN") or entry.get("id") or ""),
                            body=str(message),
                            sent_at=sent_at,
                            from_participant=True,
                            raw=entry,
                        )
                    ],
                    post_external_id=account_external_id,
                    raw=entry,
                )
            )

        return ConversationPage(threads=threads, next_cursor=None)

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
                "LinkedIn messaging is not available for automation, so this must stay human",
                error_class=ErrorClass.VALIDATION_FAILED,
                code="dm_unsupported",
            )
        profile = await self.fetch_profile(token)
        payload = await self.http.request(
            "POST",
            f"{REST}/socialActions/{thread.post_external_id or thread.external_thread_id}/comments",
            token=token.access_token,
            json={
                "actor": f"urn:li:person:{profile.external_id}",
                "object": thread.post_external_id or thread.external_thread_id,
                "message": {"text": body},
                "parentComment": thread.external_thread_id,
            },
            headers={"content-type": "application/json"},
            attempts=1,
        )
        return SendResult(external_id=str(payload.get("$URN") or payload.get("id") or ""), raw=payload)

    async def apply_moderation(
        self, token: TokenBundle, *, external_comment_id: str, action: str
    ) -> None:
        if action == "delete":
            await self.http.request(
                "DELETE",
                f"{REST}/socialActions/{external_comment_id}",
                token=token.access_token,
                expect_json=False,
                attempts=1,
            )
            return
        if action == "like":
            profile = await self.fetch_profile(token)
            await self.http.request(
                "POST",
                f"{REST}/socialActions/{external_comment_id}/likes",
                token=token.access_token,
                json={"actor": f"urn:li:person:{profile.external_id}"},
                headers={"content-type": "application/json"},
                attempts=1,
            )


def _epoch(value: Any) -> datetime:
    try:
        return datetime.fromtimestamp(int(value) / 1000, tz=UTC)
    except (TypeError, ValueError):
        return datetime.now(UTC)
