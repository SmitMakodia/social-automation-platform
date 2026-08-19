from __future__ import annotations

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
    PublishTarget,
    TokenBundle,
)
from app.platforms.live_base import LiveAdapter, OAuthSpec

API_BASE = "https://api.pinterest.com/v5"


class PinterestAdapter(LiveAdapter):
    platform = Platform.PINTEREST
    api_base = API_BASE
    oauth = OAuthSpec(
        authorize_url="https://www.pinterest.com/oauth/",
        token_url="https://api.pinterest.com/v5/oauth/token",
        scope_separator=",",
        client_auth="basic",
    )

    async def fetch_profile(self, token: TokenBundle) -> AccountProfile:
        payload = await self.http.request(
            "GET", "/user_account", token=token.access_token, attempts=2
        )
        username = str(payload.get("username") or "")
        if not username:
            raise PlatformError(
                "Pinterest returned no account record",
                error_class=ErrorClass.PERMISSION_DENIED,
                code="no_account",
                response=payload,
            )
        return AccountProfile(
            external_id=str(payload.get("id") or username),
            handle=username,
            display_name=str(payload.get("business_name") or username),
            avatar_url=payload.get("profile_image"),
            profile_url=f"https://www.pinterest.com/{username}/",
            extra={"account_type": payload.get("account_type")},
        )

    async def list_targets(self, token: TokenBundle) -> list[PublishTarget]:
        payload = await self.http.request(
            "GET",
            "/boards",
            token=token.access_token,
            params={"page_size": 100},
            attempts=2,
        )
        targets: list[PublishTarget] = []
        for index, board in enumerate(payload.get("items", []) or []):
            targets.append(
                PublishTarget(
                    kind="board",
                    external_id=str(board["id"]),
                    name=str(board.get("name") or board["id"]),
                    is_default=index == 0,
                    metadata={
                        "privacy": board.get("privacy"),
                        "pin_count": board.get("pin_count"),
                    },
                )
            )
        return targets

    async def publish(self, token: TokenBundle, job: PublishJob) -> PublishResult:
        board_id = self.require_target(job)
        self.require_media(job)
        self.require_public_urls(job)

        item = job.media[0]
        if item.kind == "video":
            raise PlatformError(
                "Pinterest video pins need a registered media upload, which this adapter does "
                "not perform yet. Publish an image pin, or register the video first.",
                error_class=ErrorClass.VALIDATION_FAILED,
                code="video_not_supported",
            )

        media_source: dict[str, Any] = {
            "source_type": "image_url",
            "url": item.public_url,
        }
        if len(job.media) > 1:
            media_source = {
                "source_type": "multiple_image_urls",
                "items": [
                    {"url": asset.public_url}
                    for asset in job.media[: self.manifest.media.carousel_max or 5]
                ],
                "index": 0,
            }

        payload: dict[str, Any] = {
            "board_id": board_id,
            "media_source": media_source,
            "title": str(job.options.get("title") or job.body[:100]),
            "description": job.body[: self.manifest.text.max_chars or 800],
        }
        if job.options.get("link"):
            payload["link"] = job.options["link"]
        if item.alt_text:
            payload["alt_text"] = item.alt_text[:500]

        headers = {"content-type": "application/json"}
        response = await self.http.request(
            "POST", "/pins", token=token.access_token, json=payload, headers=headers, attempts=1
        )
        pin_id = response.get("id")
        if not pin_id:
            raise PlatformError(
                "Pinterest accepted the request but returned no pin id",
                error_class=ErrorClass.UNKNOWN,
                code="missing_pin_id",
                response=response,
            )

        return PublishResult(
            external_post_id=str(pin_id),
            permalink=f"https://www.pinterest.com/pin/{pin_id}/",
            published_at=datetime.now(UTC),
            units_consumed=1,
            raw=response,
        )

    async def fetch_post_metrics(self, token: TokenBundle, external_post_id: str) -> MetricSample:
        try:
            payload = await self.http.request(
                "GET",
                f"/pins/{external_post_id}/analytics",
                token=token.access_token,
                params={
                    "start_date": _days_ago(29),
                    "end_date": _days_ago(0),
                    "metric_types": "IMPRESSION,SAVE,PIN_CLICK,OUTBOUND_CLICK",
                },
                attempts=2,
            )
        except PlatformError as exc:
            if exc.error_class is ErrorClass.RATE_LIMITED:
                raise
            return MetricSample(captured_at=datetime.now(UTC), raw={"unavailable": exc.message})

        totals = _summary(payload)
        impressions = int(totals.get("IMPRESSION") or 0)
        return MetricSample(
            captured_at=datetime.now(UTC),
            impressions=impressions,
            reach=impressions,
            likes=0,
            comments=0,
            shares=0,
            saves=int(totals.get("SAVE") or 0),
            clicks=int(totals.get("PIN_CLICK") or 0) + int(totals.get("OUTBOUND_CLICK") or 0),
            raw=payload,
        )

    async def fetch_account_metrics(
        self, token: TokenBundle, account_external_id: str
    ) -> AccountMetricSample:
        profile = await self.http.request(
            "GET", "/user_account", token=token.access_token, attempts=2
        )
        return AccountMetricSample(
            captured_at=datetime.now(UTC),
            followers=int(profile.get("follower_count") or 0),
            following=int(profile.get("following_count") or 0),
            raw=profile,
        )

    async def fetch_conversations(
        self, token: TokenBundle, account_external_id: str, cursor: str | None = None
    ) -> ConversationPage:
        return ConversationPage(threads=[])


def _summary(payload: dict[str, Any]) -> dict[str, Any]:
    for key in ("all", "ALL"):
        entry = payload.get(key)
        if isinstance(entry, dict):
            summary = entry.get("summary_metrics") or entry.get("lifetime_metrics")
            if isinstance(summary, dict):
                return summary
    summary = payload.get("summary_metrics") or payload.get("lifetime_metrics")
    return summary if isinstance(summary, dict) else {}


def _days_ago(days: int) -> str:
    from datetime import timedelta

    return (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%d")
