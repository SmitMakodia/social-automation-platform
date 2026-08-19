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
    MetricSample,
    PlatformError,
    PublishJob,
    PublishResult,
    PublishTarget,
    SendResult,
    TokenBundle,
)
from app.platforms.live_base import LiveAdapter, OAuthSpec

API_BASE = "https://oauth.reddit.com"


class RedditAdapter(LiveAdapter):
    platform = Platform.REDDIT
    api_base = API_BASE
    oauth = OAuthSpec(
        authorize_url="https://www.reddit.com/api/v1/authorize",
        token_url="https://www.reddit.com/api/v1/access_token",
        scope_separator=" ",
        client_auth="basic",
        extra_authorize_params=(("duration", "permanent"),),
    )

    def static_headers(self) -> dict[str, str]:
        agent = str(
            self.credentials.extra.get("user_agent") or settings.reddit_user_agent or ""
        ).strip()
        if not agent:
            agent = f"web:social-automation-platform:v1.0.0 (+{settings.app_base_url})"
        return {"user-agent": agent, "raw_json": "1"}

    async def fetch_profile(self, token: TokenBundle) -> AccountProfile:
        payload = await self.http.request(
            "GET", "/api/v1/me", token=token.access_token, attempts=2
        )
        name = str(payload.get("name") or "")
        if not name:
            raise PlatformError(
                "Reddit returned no account record",
                error_class=ErrorClass.PERMISSION_DENIED,
                code="no_account",
                response=payload,
            )
        return AccountProfile(
            external_id=str(payload.get("id") or name),
            handle=name,
            display_name=name,
            avatar_url=(payload.get("icon_img") or "").split("?")[0] or None,
            profile_url=f"https://www.reddit.com/user/{name}/",
            extra={"total_karma": payload.get("total_karma")},
        )

    async def list_targets(self, token: TokenBundle) -> list[PublishTarget]:
        payload = await self.http.request(
            "GET",
            "/subreddits/mine/subscriber",
            token=token.access_token,
            params={"limit": 100},
            attempts=2,
        )
        targets: list[PublishTarget] = []
        for index, child in enumerate((payload.get("data") or {}).get("children") or []):
            data = child.get("data") or {}
            name = str(data.get("display_name_prefixed") or data.get("display_name") or "")
            if not name:
                continue
            targets.append(
                PublishTarget(
                    kind="subreddit",
                    external_id=str(data.get("display_name") or name.lstrip("r/")),
                    name=name,
                    is_default=index == 0,
                    metadata={
                        "subscribers": data.get("subscribers"),
                        "over_18": data.get("over18"),
                        "submission_type": data.get("submission_type"),
                    },
                )
            )
        return targets

    async def flairs(self, token: TokenBundle, subreddit: str) -> list[dict[str, Any]]:
        try:
            payload = await self.http.request(
                "GET",
                f"/r/{subreddit}/api/link_flair_v2",
                token=token.access_token,
                attempts=1,
            )
        except PlatformError:
            return []
        return payload if isinstance(payload, list) else []

    async def publish(self, token: TokenBundle, job: PublishJob) -> PublishResult:
        subreddit = self.require_target(job).lstrip("r/")
        title = str(job.options.get("title") or job.body[:300]).strip()
        if not title:
            raise PlatformError(
                "Reddit requires a title on every submission",
                error_class=ErrorClass.VALIDATION_FAILED,
                code="title_required",
            )

        data: dict[str, Any] = {
            "sr": subreddit,
            "title": title[: self.manifest.text.title_max_chars or 300],
            "api_type": "json",
            "resubmit": "false",
            "sendreplies": "true",
        }

        link = job.options.get("link")
        if link:
            data["kind"] = "link"
            data["url"] = str(link)
        elif job.media and job.media[0].public_url:
            data["kind"] = "image" if job.media[0].kind == "image" else "video"
            data["url"] = job.media[0].public_url
        else:
            data["kind"] = "self"
            data["text"] = job.body

        flair_id = job.options.get("flair_id")
        if flair_id:
            data["flair_id"] = str(flair_id)
        if job.options.get("nsfw"):
            data["nsfw"] = "true"
        if job.options.get("spoiler"):
            data["spoiler"] = "true"

        response = await self.http.request(
            "POST", "/api/submit", token=token.access_token, data=data, attempts=1
        )
        return self._result(response, subreddit)

    def _result(self, response: dict[str, Any], subreddit: str) -> PublishResult:
        payload = ((response.get("json") or {}).get("data")) or {}
        errors = (response.get("json") or {}).get("errors") or []

        if errors:
            first = errors[0]
            message = " ".join(str(part) for part in first) if isinstance(first, list) else str(first)
            code = str(first[0]) if isinstance(first, list) and first else "submit_failed"
            error_class = (
                ErrorClass.DUPLICATE_CONTENT
                if "ALREADY_SUB" in code.upper()
                else ErrorClass.VALIDATION_FAILED
            )
            raise PlatformError(
                f"Reddit rejected the submission: {message}",
                error_class=error_class,
                code=code,
                response=response,
            )

        post_id = payload.get("id") or payload.get("name")
        url = payload.get("url")
        if not post_id:
            raise PlatformError(
                "Reddit accepted the submission but returned no id",
                error_class=ErrorClass.UNKNOWN,
                code="missing_post_id",
                response=response,
            )

        return PublishResult(
            external_post_id=str(payload.get("name") or f"t3_{post_id}"),
            permalink=str(url or f"https://www.reddit.com/r/{subreddit}/comments/{post_id}/"),
            published_at=datetime.now(UTC),
            units_consumed=1,
            raw=response,
        )

    async def fetch_post_metrics(self, token: TokenBundle, external_post_id: str) -> MetricSample:
        fullname = external_post_id if external_post_id.startswith("t3_") else f"t3_{external_post_id}"
        payload = await self.http.request(
            "GET", "/api/info", token=token.access_token, params={"id": fullname}, attempts=2
        )
        children = (payload.get("data") or {}).get("children") or []
        data = (children[0].get("data") if children else {}) or {}

        score = int(data.get("score") or 0)
        views = int(data.get("view_count") or 0)

        return MetricSample(
            captured_at=datetime.now(UTC),
            impressions=max(views, score),
            reach=views or score,
            likes=int(data.get("ups") or score),
            comments=int(data.get("num_comments") or 0),
            shares=0,
            saves=0,
            clicks=int(data.get("num_crossposts") or 0),
            raw=data,
        )

    async def fetch_account_metrics(
        self, token: TokenBundle, account_external_id: str
    ) -> AccountMetricSample:
        payload = await self.http.request(
            "GET", "/api/v1/me", token=token.access_token, attempts=2
        )
        return AccountMetricSample(
            captured_at=datetime.now(UTC),
            followers=int(payload.get("total_karma") or 0),
            raw=payload,
        )

    async def fetch_conversations(
        self, token: TokenBundle, account_external_id: str, cursor: str | None = None
    ) -> ConversationPage:
        params: dict[str, Any] = {"limit": 25}
        if cursor:
            params["after"] = cursor

        payload = await self.http.request(
            "GET", "/message/inbox", token=token.access_token, params=params, attempts=2
        )
        listing = payload.get("data") or {}
        threads: list[ConversationThread] = []

        for child in listing.get("children") or []:
            data = child.get("data") or {}
            kind = "comment" if child.get("kind") == "t1" else "dm"
            sent_at = datetime.fromtimestamp(float(data.get("created_utc") or 0), tz=UTC)
            author = str(data.get("author") or "unknown")
            threads.append(
                ConversationThread(
                    kind=kind,
                    external_thread_id=str(data.get("name") or data.get("id") or ""),
                    participant_external_id=author,
                    participant_handle=author,
                    participant_name=author,
                    messages=[
                        InboundMessage(
                            external_id=str(data.get("name") or data.get("id") or ""),
                            body=str(data.get("body") or ""),
                            sent_at=sent_at,
                            from_participant=True,
                            raw=data,
                        )
                    ],
                    post_external_id=str(data.get("link_id") or "") or None,
                    raw=data,
                )
            )

        return ConversationPage(threads=threads, next_cursor=listing.get("after"))

    async def send_reply(
        self,
        token: TokenBundle,
        *,
        thread: ConversationThread,
        body: str,
        mode: str = "reply",
    ) -> SendResult:
        payload = await self.http.request(
            "POST",
            "/api/comment",
            token=token.access_token,
            data={"api_type": "json", "thing_id": thread.external_thread_id, "text": body},
            attempts=1,
        )
        errors = (payload.get("json") or {}).get("errors") or []
        if errors:
            raise PlatformError(
                f"Reddit refused the reply: {errors[0]}",
                error_class=ErrorClass.VALIDATION_FAILED,
                code="reply_rejected",
                response=payload,
            )
        things = ((payload.get("json") or {}).get("data") or {}).get("things") or []
        external = ((things[0].get("data") if things else {}) or {}).get("name") or ""
        return SendResult(external_id=str(external), raw=payload)

    async def apply_moderation(
        self, token: TokenBundle, *, external_comment_id: str, action: str
    ) -> None:
        if action == "delete":
            await self.http.request(
                "POST",
                "/api/del",
                token=token.access_token,
                data={"id": external_comment_id},
                expect_json=False,
                attempts=1,
            )
            return
        if action in {"hide", "unhide"}:
            await self.http.request(
                "POST",
                "/api/remove" if action == "hide" else "/api/approve",
                token=token.access_token,
                data={"id": external_comment_id, "spam": "false"},
                expect_json=False,
                attempts=1,
            )
            return
        if action == "like":
            await self.http.request(
                "POST",
                "/api/vote",
                token=token.access_token,
                data={"id": external_comment_id, "dir": "1"},
                expect_json=False,
                attempts=1,
            )
