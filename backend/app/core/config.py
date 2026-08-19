from __future__ import annotations

from datetime import date
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class PlatformCredentials:
    __slots__ = ("client_id", "client_secret", "redirect_path", "extra")

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        redirect_path: str,
        extra: dict[str, object] | None = None,
    ) -> None:
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_path = redirect_path
        self.extra = extra or {}

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_env: str = "development"
    app_name: str = "Social Automation Platform"
    app_secret_key: str = "insecure-development-secret-key-change-me"
    app_encryption_key: str = ""
    app_base_url: str = "http://localhost:8000"
    frontend_base_url: str = "http://localhost:3000"
    app_timezone: str = "UTC"
    log_level: str = "INFO"
    log_json: bool = False

    database_url: str = "postgresql+asyncpg://social:social@localhost:5432/social_automation"
    database_pool_size: int = 10
    database_max_overflow: int = 10
    database_statement_timeout_ms: int = 15000
    database_idle_transaction_timeout_ms: int = 120000
    database_echo: bool = False

    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    session_cookie_name: str = "sa_session"
    session_ttl_hours: int = 168
    session_cookie_secure: bool = False

    media_storage_backend: str = "filesystem"
    media_storage_root: Path = Path("./var/media")
    media_public_base_url: str = "http://localhost:8000/public/media"
    media_signed_url_ttl_seconds: int = 86400
    media_max_upload_bytes: int = 1073741824

    scheduler_claim_interval_seconds: int = 30
    scheduler_claim_batch_size: int = 200
    scheduler_lease_timeout_seconds: int = 900
    publish_max_attempts: int = 6
    publish_backoff_base_seconds: int = 15
    publish_backoff_max_seconds: int = 3600

    metrics_poll_interval_minutes: int = 30
    metrics_rollup_interval_minutes: int = 60
    token_refresh_margin_minutes: int = 120

    enable_mock_platforms: bool = True
    mock_failure_rate: float = 0.0
    mock_container_delay_seconds: int = 3

    facebook_app_id: str = ""
    facebook_app_secret: str = ""
    facebook_graph_version: str = "v23.0"
    facebook_redirect_path: str = "/api/v1/oauth/facebook/callback"

    instagram_app_id: str = ""
    instagram_app_secret: str = ""
    instagram_redirect_path: str = "/api/v1/oauth/instagram/callback"

    threads_app_id: str = ""
    threads_app_secret: str = ""
    threads_redirect_path: str = "/api/v1/oauth/threads/callback"

    linkedin_client_id: str = ""
    linkedin_client_secret: str = ""
    linkedin_api_version: str = "202607"
    linkedin_redirect_path: str = "/api/v1/oauth/linkedin/callback"

    x_client_id: str = ""
    x_client_secret: str = ""
    x_redirect_path: str = "/api/v1/oauth/x/callback"
    x_cost_per_post_usd: float = 0.015
    x_cost_per_link_post_usd: float = 0.20
    x_cost_per_read_usd: float = 0.005
    x_monthly_budget_usd: float = 50.0

    youtube_client_id: str = ""
    youtube_client_secret: str = ""
    youtube_redirect_path: str = "/api/v1/oauth/youtube/callback"
    youtube_daily_quota_units: int = 10000
    youtube_upload_unit_cost: int = 100

    tiktok_client_key: str = ""
    tiktok_client_secret: str = ""
    tiktok_redirect_path: str = "/api/v1/oauth/tiktok/callback"
    tiktok_client_audited: bool = False

    pinterest_app_id: str = ""
    pinterest_app_secret: str = ""
    pinterest_redirect_path: str = "/api/v1/oauth/pinterest/callback"

    reddit_client_id: str = ""
    reddit_client_secret: str = ""
    reddit_user_agent: str = "web:social-automation-platform:v1.0.0"
    reddit_redirect_path: str = "/api/v1/oauth/reddit/callback"

    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_path: str = "/api/v1/oauth/google/callback"

    ai_provider: str = "none"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-flash-lite-latest"
    openrouter_key: str = ""
    openrouter_model: str = "nvidia/nemotron-3.5-lightning:free"
    ai_monthly_token_budget: int = 2_000_000
    ai_max_output_tokens: int = 8192
    ai_thinking_budget: int = -1
    ai_cache_ttl_seconds: int = 86400

    meta_webhook_verify_token: str = ""
    webhook_signature_tolerance_seconds: int = 300

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "no-reply@example.com"

    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() in {"production", "prod"}

    @property
    def sync_database_url(self) -> str:
        return self.database_url.replace("+asyncpg", "+psycopg2").replace(
            "postgresql+psycopg2", "postgresql"
        )

    @property
    def ai_enabled(self) -> bool:
        if self.ai_provider.lower() == "none":
            return False
        return bool(self.gemini_api_key) or bool(self.openrouter_key)

    @property
    def ai_model(self) -> str:
        if self.ai_provider.lower() == "openrouter":
            return self.openrouter_model
        return self.gemini_model

    def linkedin_version_age_months(self, today: date | None = None) -> int | None:
        raw = self.linkedin_api_version.strip()
        if len(raw) != 6 or not raw.isdigit():
            return None
        year, month = int(raw[:4]), int(raw[4:])
        if not 1 <= month <= 12:
            return None
        now = today or date.today()
        return (now.year - year) * 12 + (now.month - month)

    def redirect_uri(self, path: str) -> str:
        return f"{self.app_base_url.rstrip('/')}{path}"

    def platform_credentials(self, platform: str) -> PlatformCredentials:
        table: dict[str, PlatformCredentials] = {
            "facebook": PlatformCredentials(
                self.facebook_app_id,
                self.facebook_app_secret,
                self.facebook_redirect_path,
                {"graph_version": self.facebook_graph_version},
            ),
            "instagram": PlatformCredentials(
                self.instagram_app_id or self.facebook_app_id,
                self.instagram_app_secret or self.facebook_app_secret,
                self.instagram_redirect_path,
                {"graph_version": self.facebook_graph_version},
            ),
            "threads": PlatformCredentials(
                self.threads_app_id,
                self.threads_app_secret,
                self.threads_redirect_path,
            ),
            "linkedin": PlatformCredentials(
                self.linkedin_client_id,
                self.linkedin_client_secret,
                self.linkedin_redirect_path,
                {"api_version": self.linkedin_api_version},
            ),
            "x": PlatformCredentials(
                self.x_client_id,
                self.x_client_secret,
                self.x_redirect_path,
                {
                    "cost_per_post_usd": self.x_cost_per_post_usd,
                    "cost_per_link_post_usd": self.x_cost_per_link_post_usd,
                    "cost_per_read_usd": self.x_cost_per_read_usd,
                    "monthly_budget_usd": self.x_monthly_budget_usd,
                },
            ),
            "youtube": PlatformCredentials(
                self.youtube_client_id or self.google_client_id,
                self.youtube_client_secret or self.google_client_secret,
                self.youtube_redirect_path,
                {
                    "daily_quota_units": self.youtube_daily_quota_units,
                    "upload_unit_cost": self.youtube_upload_unit_cost,
                },
            ),
            "tiktok": PlatformCredentials(
                self.tiktok_client_key,
                self.tiktok_client_secret,
                self.tiktok_redirect_path,
                {"audited": self.tiktok_client_audited},
            ),
            "pinterest": PlatformCredentials(
                self.pinterest_app_id,
                self.pinterest_app_secret,
                self.pinterest_redirect_path,
            ),
            "reddit": PlatformCredentials(
                self.reddit_client_id,
                self.reddit_client_secret,
                self.reddit_redirect_path,
                {"user_agent": self.reddit_user_agent},
            ),
            "google": PlatformCredentials(
                self.google_client_id,
                self.google_client_secret,
                self.google_redirect_path,
            ),
        }
        if platform not in table:
            raise KeyError(f"unknown platform: {platform}")
        return table[platform]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
