from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from app.models.enums import ErrorClass
from app.platforms.base import (
    AccountMetricSample,
    MetricSample,
    PlatformError,
    TokenBundle,
)
from app.platforms.live_base import LiveAdapter

GRAPH_VERSION = "v21.0"
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_VERSION}"

AUTH_SUBCODES = {
    458: "The user removed the app. They must reconnect.",
    459: "The user is checkpointed and must log in to Facebook directly.",
    460: "The password changed, so the token is dead.",
    463: "The token expired.",
    464: "The user is unconfirmed.",
    467: "The token is invalid because the user logged out.",
}

RATE_LIMIT_CODES = {4, 17, 32, 613, 80001, 80002, 80003, 80004}
PERMISSION_CODES = {10, 200, 299, 3, 33}


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value)
    return None


class MetaAdapter(LiveAdapter):
    api_base = GRAPH_BASE

    def __init__(self) -> None:
        super().__init__()
        version = str(self.credentials.extra.get("graph_version") or "").strip()
        if version and version != GRAPH_VERSION and self.api_base == GRAPH_BASE:
            self.api_base = f"https://graph.facebook.com/{version}"
            self.http.base_url = self.api_base

    @property
    def graph_version(self) -> str:
        return self.api_base.rstrip("/").rsplit("/", 1)[-1]

    def classify_meta(self, payload: dict[str, Any], fallback: ErrorClass) -> ErrorClass:
        error = payload.get("error")
        if not isinstance(error, dict):
            return fallback
        code = _as_int(error.get("code"))
        subcode = _as_int(error.get("error_subcode"))

        if code == 190 or subcode in AUTH_SUBCODES:
            return ErrorClass.AUTH_EXPIRED
        if code in RATE_LIMIT_CODES:
            return ErrorClass.RATE_LIMITED
        if code in PERMISSION_CODES:
            return ErrorClass.PERMISSION_DENIED
        if code == 506:
            return ErrorClass.DUPLICATE_CONTENT
        if code == 9007:
            return ErrorClass.MEDIA_PROCESSING
        return fallback

    async def graph(
        self,
        method: str,
        path: str,
        *,
        token: TokenBundle,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            return await self.http.request(
                method,
                path,
                token=token.access_token,
                params=params,
                data=data,
            )
        except PlatformError as exc:
            refined = self.classify_meta(exc.response, exc.error_class)
            if refined is exc.error_class:
                raise
            raise PlatformError(
                exc.message,
                error_class=refined,
                code=exc.code,
                http_status=exc.http_status,
                retry_after_seconds=exc.retry_after_seconds,
                response=exc.response,
            ) from exc

    async def exchange_long_lived(self, token: TokenBundle) -> TokenBundle:
        credentials = self.require_credentials()
        payload = await self.http.request(
            "GET",
            "/oauth/access_token",
            params={
                "grant_type": "fb_exchange_token",
                "client_id": credentials.client_id,
                "client_secret": credentials.client_secret,
                "fb_exchange_token": token.access_token,
            },
            attempts=2,
        )
        return self.token_from_payload(payload, previous=token)

    async def refresh(self, token: TokenBundle) -> TokenBundle:
        return await self.exchange_long_lived(token)

    async def poll_container(
        self,
        token: TokenBundle,
        container_id: str,
        *,
        status_field: str = "status_code",
    ) -> dict[str, Any]:
        spec = self.manifest.publish
        interval = max(1, spec.poll_interval_s)
        deadline = datetime.now(UTC) + timedelta(seconds=max(interval, spec.poll_timeout_s))
        terminal = set(spec.poll_terminal) or {"FINISHED", "ERROR"}
        last: dict[str, Any] = {}

        while datetime.now(UTC) < deadline:
            last = await self.graph(
                "GET",
                f"/{container_id}",
                token=token,
                params={"fields": f"{status_field},status"},
            )
            state = str(last.get(status_field) or "").upper()

            if state == "FINISHED":
                return last
            if state in {"ERROR", "EXPIRED"}:
                raise PlatformError(
                    f"{self.manifest.label} could not process the media: "
                    f"{last.get('status') or state}",
                    error_class=ErrorClass.VALIDATION_FAILED,
                    code=f"container_{state.lower()}",
                    response=last,
                )
            if state and state in terminal and state != "IN_PROGRESS":
                return last

            await asyncio.sleep(interval)

        raise PlatformError(
            f"{self.manifest.label} did not finish processing within "
            f"{spec.poll_timeout_s}s, so the publish was not attempted",
            error_class=ErrorClass.MEDIA_PROCESSING,
            code="container_timeout",
            retry_after_seconds=interval * 4,
            response=last,
        )

    def insights_to_sample(self, payload: dict[str, Any]) -> MetricSample:
        values: dict[str, int] = {}
        for entry in payload.get("data", []) or []:
            name = str(entry.get("name") or "")
            series = entry.get("values") or []
            if not series:
                continue
            raw = series[-1].get("value", 0)
            values[name] = int(raw) if isinstance(raw, int | float) else 0

        reach = values.get("reach", 0)
        impressions = values.get("impressions") or values.get("views") or reach

        return MetricSample(
            captured_at=datetime.now(UTC),
            impressions=max(impressions, reach),
            reach=reach,
            likes=values.get("likes", 0),
            comments=values.get("comments", 0),
            shares=values.get("shares", 0),
            saves=values.get("saved", 0),
            clicks=values.get("profile_visits", 0) or values.get("website_clicks", 0),
            video_views=values.get("video_views", 0) or values.get("plays", 0),
            watch_time_ms=int(values.get("ig_reels_video_view_total_time", 0)),
            raw=payload,
        )

    def account_insights_to_sample(
        self, payload: dict[str, Any], followers: int
    ) -> AccountMetricSample:
        values: dict[str, int] = {}
        for entry in payload.get("data", []) or []:
            name = str(entry.get("name") or "")
            series = entry.get("values") or []
            if series:
                raw = series[-1].get("value", 0)
                values[name] = int(raw) if isinstance(raw, int | float) else 0

        return AccountMetricSample(
            captured_at=datetime.now(UTC),
            followers=followers,
            following=0,
            profile_views=values.get("profile_views", 0),
            impressions=values.get("impressions", 0),
            reach=values.get("reach", 0),
            raw=payload,
        )
