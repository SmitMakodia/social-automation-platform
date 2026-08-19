from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

import httpx

from app.core.config import settings
from app.core.log import get_logger
from app.models.enums import ErrorClass
from app.platforms.base import PlatformError

logger = get_logger("platform.http")

DEFAULT_TIMEOUT = httpx.Timeout(connect=10.0, read=45.0, write=60.0, pool=10.0)
UPLOAD_TIMEOUT = httpx.Timeout(connect=10.0, read=300.0, write=600.0, pool=10.0)

REDACTED = "[redacted]"
SENSITIVE_KEYS = frozenset(
    {
        "access_token",
        "refresh_token",
        "client_secret",
        "code",
        "code_verifier",
        "authorization",
        "password",
        "id_token",
    }
)


def _is_secret(key: str, value: Any) -> bool:
    if key not in SENSITIVE_KEYS:
        return False
    return not (key == "code" and not isinstance(value, str))


def redact(payload: Any, *, depth: int = 0) -> Any:
    if depth > 6:
        return "[truncated]"
    if isinstance(payload, Mapping):
        return {
            key: (
                REDACTED
                if _is_secret(str(key).lower(), value)
                else redact(value, depth=depth + 1)
            )
            for key, value in payload.items()
        }
    if isinstance(payload, list):
        return [redact(item, depth=depth + 1) for item in payload[:20]]
    if isinstance(payload, str) and len(payload) > 400:
        return payload[:400] + "…"
    return payload


def parse_retry_after(response: httpx.Response) -> int | None:
    for header in ("retry-after", "x-ratelimit-reset-after", "x-rate-limit-reset"):
        raw = response.headers.get(header)
        if not raw:
            continue
        try:
            value = int(float(raw))
        except (TypeError, ValueError):
            continue
        if header == "x-rate-limit-reset" and value > 10_000_000:
            import time

            value = int(value - time.time())
        if value >= 0:
            return min(value, 24 * 3600)
    return None


def classify_status(status: int) -> ErrorClass:
    if status in {401, 403}:
        return ErrorClass.AUTH_EXPIRED if status == 401 else ErrorClass.PERMISSION_DENIED
    if status == 429:
        return ErrorClass.RATE_LIMITED
    if status == 409:
        return ErrorClass.DUPLICATE_CONTENT
    if status in {408, 425}:
        return ErrorClass.TRANSIENT
    if 400 <= status < 500:
        return ErrorClass.VALIDATION_FAILED
    if status >= 500:
        return ErrorClass.TRANSIENT
    return ErrorClass.UNKNOWN


def body_of(response: httpx.Response) -> dict[str, Any]:
    try:
        payload = response.json()
    except ValueError:
        return {"raw": response.text[:800]}
    if isinstance(payload, dict):
        return payload
    return {"raw": payload}


class PlatformHttp:
    def __init__(
        self,
        platform: str,
        *,
        base_url: str = "",
        default_headers: dict[str, str] | None = None,
        timeout: httpx.Timeout | None = None,
    ) -> None:
        self.platform = platform
        self.base_url = base_url.rstrip("/")
        self.default_headers = default_headers or {}
        self.timeout = timeout or DEFAULT_TIMEOUT

    def _url(self, path: str) -> str:
        if path.startswith("http://") or path.startswith("https://"):
            return path
        return f"{self.base_url}/{path.lstrip('/')}"

    async def request(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        params: dict[str, Any] | None = None,
        json: Any | None = None,
        data: Any | None = None,
        files: Any | None = None,
        content: bytes | None = None,
        headers: dict[str, str] | None = None,
        timeout: httpx.Timeout | None = None,  # noqa: ASYNC109
        auth: tuple[str, str] | None = None,
        expect_json: bool = True,
        attempts: int = 3,
    ) -> dict[str, Any]:
        url = self._url(path)
        merged = {**self.default_headers, **(headers or {})}
        if token:
            merged.setdefault("authorization", f"Bearer {token}")

        last_error: PlatformError | None = None

        for attempt in range(1, max(1, attempts) + 1):
            try:
                async with httpx.AsyncClient(timeout=timeout or self.timeout) as client:
                    response = await client.request(
                        method.upper(),
                        url,
                        params=params,
                        json=json,
                        data=data,
                        files=files,
                        content=content,
                        headers=merged,
                        auth=auth,
                    )
            except httpx.TimeoutException as exc:
                last_error = PlatformError(
                    f"{self.platform} timed out on {method.upper()} {path}",
                    error_class=ErrorClass.TRANSIENT,
                    code="timeout",
                )
                logger.warning("platform_timeout", platform=self.platform, path=path, error=str(exc))
            except httpx.HTTPError as exc:
                last_error = PlatformError(
                    f"{self.platform} connection failed on {method.upper()} {path}",
                    error_class=ErrorClass.TRANSIENT,
                    code="connection_failed",
                )
                logger.warning("platform_connect", platform=self.platform, path=path, error=str(exc))
            else:
                if response.is_success:
                    if not expect_json:
                        return {"status": response.status_code, "text": response.text}
                    return body_of(response) if response.content else {}

                error = self.to_error(response, method=method, path=path)
                if error.is_terminal or not self._retryable(error):
                    raise error
                last_error = error

            if attempt < attempts:
                await asyncio.sleep(min(2**attempt, 8))

        raise last_error or PlatformError(
            f"{self.platform} request failed", error_class=ErrorClass.UNKNOWN
        )

    async def fetch_bytes(self, url: str, *, token: str | None = None) -> bytes:
        headers = dict(self.default_headers)
        if token:
            headers["authorization"] = f"Bearer {token}"
        try:
            async with httpx.AsyncClient(timeout=UPLOAD_TIMEOUT, follow_redirects=True) as client:
                response = await client.get(url, headers=headers)
        except httpx.HTTPError as exc:
            raise PlatformError(
                f"{self.platform} could not download the asset",
                error_class=ErrorClass.TRANSIENT,
                code="asset_download_failed",
            ) from exc

        if not response.is_success:
            raise self.to_error(response, method="GET", path=url)
        return response.content

    async def send_bytes(
        self,
        method: str,
        url: str,
        payload: bytes,
        *,
        token: str | None = None,
        headers: dict[str, str] | None = None,
        expect_json: bool = False,
    ) -> dict[str, Any]:
        merged = {**self.default_headers, **(headers or {})}
        if token:
            merged.setdefault("authorization", f"Bearer {token}")
        try:
            async with httpx.AsyncClient(timeout=UPLOAD_TIMEOUT) as client:
                response = await client.request(
                    method.upper(), url, content=payload, headers=merged
                )
        except httpx.HTTPError as exc:
            raise PlatformError(
                f"{self.platform} upload failed to complete",
                error_class=ErrorClass.TRANSIENT,
                code="upload_failed",
            ) from exc

        if not response.is_success:
            raise self.to_error(response, method=method, path=url)
        if expect_json and response.content:
            return body_of(response)
        return {
            "status": response.status_code,
            "headers": dict(response.headers),
            "text": response.text[:2000],
        }

    def _retryable(self, error: PlatformError) -> bool:
        return error.error_class in {ErrorClass.TRANSIENT, ErrorClass.UNKNOWN}

    def to_error(self, response: httpx.Response, *, method: str, path: str) -> PlatformError:
        payload = body_of(response)
        error_class = classify_status(response.status_code)
        message, code = self.describe(payload, response.status_code)

        logger.warning(
            "platform_error",
            platform=self.platform,
            method=method.upper(),
            path=path,
            status=response.status_code,
            error_class=error_class.value,
            code=code,
            body=redact(payload),
        )

        return PlatformError(
            message,
            error_class=error_class,
            code=code,
            http_status=response.status_code,
            retry_after_seconds=parse_retry_after(response),
            response=redact(payload),
        )

    def describe(self, payload: dict[str, Any], status: int) -> tuple[str, str | None]:
        error = payload.get("error")
        if isinstance(error, dict):
            message = error.get("message") or error.get("error_description") or str(error)
            code = error.get("code") or error.get("type")
            return str(message)[:400], str(code) if code is not None else None
        if isinstance(error, str):
            description = payload.get("error_description") or payload.get("message")
            return str(description or error)[:400], error
        for key in ("message", "detail", "error_description", "errorMessage"):
            value = payload.get(key)
            if isinstance(value, str) and value:
                return value[:400], payload.get("code") or payload.get("status")
        return f"{self.platform} returned HTTP {status}", None


def user_agent() -> str:
    return f"{settings.app_name.replace(' ', '-')}/1.0 (+{settings.app_base_url})"
