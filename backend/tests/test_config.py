from __future__ import annotations

from datetime import date

from app.core.config import Settings


def _settings(version: str) -> Settings:
    return Settings(linkedin_api_version=version)


def test_linkedin_version_age_counts_whole_months() -> None:
    settings = _settings("202601")
    assert settings.linkedin_version_age_months(date(2026, 1, 15)) == 0
    assert settings.linkedin_version_age_months(date(2026, 7, 1)) == 6
    assert settings.linkedin_version_age_months(date(2027, 1, 1)) == 12


def test_linkedin_version_rejects_malformed_values() -> None:
    for value in ("", "2026", "2026-06", "202613", "20260a"):
        assert _settings(value).linkedin_version_age_months(date(2026, 8, 1)) is None


def test_shipped_linkedin_version_is_not_already_sunset() -> None:
    age = Settings().linkedin_version_age_months()
    assert age is not None
    assert age < 12, "LINKEDIN_API_VERSION default has aged out and returns 426 Upgrade Required"
