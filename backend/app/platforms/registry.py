from __future__ import annotations

from dataclasses import dataclass

from app.core.config import settings
from app.core.errors import NotConfiguredError
from app.models.enums import Platform
from app.platforms.base import PlatformAdapter
from app.platforms.capabilities import CapabilityManifest, manifest_for
from app.platforms.mock.adapter import MockAdapter

_LIVE_BUILDERS: dict[Platform, str] = {
    Platform.FACEBOOK: "app.platforms.facebook.adapter:FacebookAdapter",
    Platform.INSTAGRAM: "app.platforms.instagram.adapter:InstagramAdapter",
    Platform.THREADS: "app.platforms.threads.adapter:ThreadsAdapter",
    Platform.LINKEDIN: "app.platforms.linkedin.adapter:LinkedInAdapter",
    Platform.X: "app.platforms.x.adapter:XAdapter",
    Platform.YOUTUBE: "app.platforms.youtube.adapter:YouTubeAdapter",
    Platform.TIKTOK: "app.platforms.tiktok.adapter:TikTokAdapter",
    Platform.PINTEREST: "app.platforms.pinterest.adapter:PinterestAdapter",
    Platform.REDDIT: "app.platforms.reddit.adapter:RedditAdapter",
}

_mock_cache: dict[Platform, MockAdapter] = {}
_live_cache: dict[Platform, PlatformAdapter] = {}


@dataclass(frozen=True, slots=True)
class PlatformStatus:
    platform: Platform
    label: str
    configured: bool
    using_mock: bool
    missing_env: tuple[str, ...]


def is_configured(platform: Platform) -> bool:
    return settings.platform_credentials(platform.value).configured


def uses_mock(platform: Platform) -> bool:
    if not is_configured(platform):
        return True
    return settings.enable_mock_platforms and settings.app_env.lower() != "production"


def _load_live(platform: Platform) -> PlatformAdapter:
    if platform in _live_cache:
        return _live_cache[platform]

    from importlib import import_module

    module_path, class_name = _LIVE_BUILDERS[platform].split(":")
    try:
        module = import_module(module_path)
    except ModuleNotFoundError as exc:
        raise NotConfiguredError(
            f"The live {platform.value} adapter is not available in this build",
            details={"platform": platform.value},
        ) from exc

    adapter = getattr(module, class_name)()
    _live_cache[platform] = adapter
    return adapter


def adapter_for(platform: Platform) -> PlatformAdapter:
    if uses_mock(platform):
        if platform not in _mock_cache:
            _mock_cache[platform] = MockAdapter(platform)
        return _mock_cache[platform]
    return _load_live(platform)


def manifest(platform: Platform) -> CapabilityManifest:
    return manifest_for(platform)


def _missing_env(platform: Platform) -> tuple[str, ...]:
    prefix_map = {
        Platform.FACEBOOK: ("FACEBOOK_APP_ID", "FACEBOOK_APP_SECRET"),
        Platform.INSTAGRAM: ("INSTAGRAM_APP_ID", "INSTAGRAM_APP_SECRET"),
        Platform.THREADS: ("THREADS_APP_ID", "THREADS_APP_SECRET"),
        Platform.LINKEDIN: ("LINKEDIN_CLIENT_ID", "LINKEDIN_CLIENT_SECRET"),
        Platform.X: ("X_CLIENT_ID", "X_CLIENT_SECRET"),
        Platform.YOUTUBE: ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET"),
        Platform.TIKTOK: ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET"),
        Platform.PINTEREST: ("PINTEREST_APP_ID", "PINTEREST_APP_SECRET"),
        Platform.REDDIT: ("REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET"),
    }
    if is_configured(platform):
        return ()
    return prefix_map[platform]


def status() -> list[PlatformStatus]:
    return [
        PlatformStatus(
            platform=platform,
            label=manifest_for(platform).label,
            configured=is_configured(platform),
            using_mock=uses_mock(platform),
            missing_env=_missing_env(platform),
        )
        for platform in Platform
    ]


def reset_cache() -> None:
    _mock_cache.clear()
    _live_cache.clear()
