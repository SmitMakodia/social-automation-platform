from __future__ import annotations

import pytest

from app.models.enums import Platform
from app.platforms.capabilities import (
    MediaCandidate,
    all_manifests,
    blocking,
    count_hashtags,
    effective_length,
    estimate_cost,
    manifest_for,
    validate,
)


def codes(issues) -> set[str]:
    return {issue.code for issue in issues}


def test_every_platform_has_a_manifest() -> None:
    manifests = all_manifests()
    assert set(manifests) == set(Platform)
    assert len(manifests) == 9


def test_color_slots_are_unique() -> None:
    slots = [m.color_slot for m in all_manifests().values()]
    assert len(slots) == len(set(slots)), "two platforms sharing a slot would repaint on filter"
    assert sorted(slots) == list(range(9))


def test_x_counts_links_as_23_characters() -> None:
    spec = manifest_for(Platform.X).text
    short = "Check this out https://x.co/a"
    long_url = "Check this out https://example.com/" + "a" * 200

    assert effective_length(short, spec) == len("Check this out ") + 23
    assert effective_length(long_url, spec) == len("Check this out ") + 23


def test_x_rejects_over_length_after_link_expansion() -> None:
    body = "x" * 260 + " https://a.co/b"
    issues = validate(Platform.X, body=body)
    assert "text_too_long" in codes(issues)


def test_x_link_post_costs_thirteen_times_more() -> None:
    plain = estimate_cost(Platform.X, "hello world")
    linked = estimate_cost(Platform.X, "hello https://example.com")
    assert plain == pytest.approx(0.015)
    assert linked == pytest.approx(0.20)
    assert estimate_cost(Platform.THREADS, "hello https://example.com") == 0.0


def test_instagram_requires_media() -> None:
    issues = validate(Platform.INSTAGRAM, body="a caption with no image")
    assert "media_required" in codes(issues)


def test_instagram_requires_public_url() -> None:
    local_only = MediaCandidate(
        kind="image",
        mime_type="image/jpeg",
        byte_size=500_000,
        width=1080,
        height=1080,
        filename="a.jpg",
        public_url=None,
    )
    issues = validate(Platform.INSTAGRAM, body="caption", media=[local_only])
    assert "media_needs_public_url" in codes(issues)

    hosted = MediaCandidate(
        kind="image",
        mime_type="image/jpeg",
        byte_size=500_000,
        width=1080,
        height=1080,
        filename="a.jpg",
        public_url="https://cdn.example.com/a.jpg",
    )
    assert blocking(validate(Platform.INSTAGRAM, body="caption", media=[hosted])) == []


def test_instagram_rejects_out_of_range_aspect() -> None:
    tall = MediaCandidate(
        kind="image",
        mime_type="image/jpeg",
        byte_size=500_000,
        width=400,
        height=1600,
        filename="a.jpg",
        public_url="https://cdn.example.com/a.jpg",
    )
    assert "media_aspect_out_of_range" in codes(validate(Platform.INSTAGRAM, body="c", media=[tall]))


def test_instagram_hashtag_cap() -> None:
    body = " ".join(f"#tag{i}" for i in range(35))
    assert count_hashtags(body) == 35
    assert "too_many_hashtags" in codes(validate(Platform.INSTAGRAM, body=body))


def test_instagram_warns_that_caption_links_are_dead() -> None:
    hosted = MediaCandidate(
        kind="image",
        mime_type="image/jpeg",
        byte_size=1000,
        width=1080,
        height=1080,
        filename="a.jpg",
        public_url="https://cdn.example.com/a.jpg",
    )
    issues = validate(Platform.INSTAGRAM, body="see https://shop.example.com", media=[hosted])
    warnings = {i.code for i in issues if i.severity == "warning"}
    assert "links_not_clickable" in warnings
    assert blocking(issues) == []


def test_threads_allows_one_hashtag_only() -> None:
    assert blocking(validate(Platform.THREADS, body="hello #one")) == []
    assert "too_many_hashtags" in codes(validate(Platform.THREADS, body="hello #one #two"))


def test_youtube_requires_title_and_declarations() -> None:
    video = MediaCandidate(
        kind="video",
        mime_type="video/mp4",
        byte_size=10_000_000,
        width=1920,
        height=1080,
        duration_ms=60_000,
        filename="v.mp4",
    )
    issues = validate(Platform.YOUTUBE, body="description", media=[video])
    assert "title_required" in codes(issues)
    assert "option_required" in codes(issues)

    ok = validate(
        Platform.YOUTUBE,
        body="description",
        media=[video],
        title="A real title",
        options={"privacy_status": "public", "made_for_kids": False},
        publish_target_id="UC123",
    )
    assert "made_for_kids" not in str(blocking(ok))


def test_reddit_requires_subreddit_and_title() -> None:
    issues = validate(Platform.REDDIT, body="body text")
    assert "title_required" in codes(issues)
    assert "target_required" in codes(issues)


def test_option_choice_is_enforced() -> None:
    issues = validate(
        Platform.TIKTOK,
        body="caption",
        media=[
            MediaCandidate(
                kind="video",
                mime_type="video/mp4",
                byte_size=5_000_000,
                width=1080,
                height=1920,
                duration_ms=15_000,
                filename="v.mp4",
            )
        ],
        options={"privacy_level": "NOT_A_REAL_LEVEL"},
    )
    assert "option_invalid" in codes(issues)


def test_carousel_limits() -> None:
    def image(name: str) -> MediaCandidate:
        return MediaCandidate(
            kind="image",
            mime_type="image/jpeg",
            byte_size=1000,
            width=1080,
            height=1080,
            filename=name,
            public_url=f"https://cdn.example.com/{name}",
        )

    eleven = [image(f"{i}.jpg") for i in range(11)]
    assert "too_many_media" in codes(validate(Platform.INSTAGRAM, body="c", media=eleven))

    five = [image(f"{i}.jpg") for i in range(5)]
    assert "too_many_media" in codes(validate(Platform.X, body="c", media=five))


def test_empty_post_is_blocked_everywhere() -> None:
    for platform in Platform:
        issues = validate(platform, body="   ")
        assert blocking(issues), f"{platform.value} accepted an empty post"


def test_video_duration_bounds() -> None:
    too_long = MediaCandidate(
        kind="video",
        mime_type="video/mp4",
        byte_size=1_000_000,
        width=1080,
        height=1080,
        duration_ms=200_000,
        filename="v.mp4",
    )
    assert "media_too_long" in codes(validate(Platform.X, body="c", media=[too_long]))

    too_short = MediaCandidate(
        kind="video",
        mime_type="video/mp4",
        byte_size=1_000_000,
        width=1080,
        height=1080,
        duration_ms=500,
        filename="v.mp4",
        public_url="https://cdn.example.com/v.mp4",
    )
    assert "media_too_short" in codes(validate(Platform.INSTAGRAM, body="c", media=[too_short]))


def test_dm_capability_matches_reality() -> None:
    assert manifest_for(Platform.THREADS).conversations.dm is False
    assert manifest_for(Platform.LINKEDIN).conversations.dm is False
    assert manifest_for(Platform.INSTAGRAM).conversations.dm is True
    assert manifest_for(Platform.INSTAGRAM).conversations.dm_window_hours == 24
    assert manifest_for(Platform.FACEBOOK).conversations.human_only_outside_window is True


def test_instagram_publish_limit_is_dynamic() -> None:
    limits = manifest_for(Platform.INSTAGRAM).limits
    assert limits.daily_publish_dynamic is True
    assert limits.daily_publish_endpoint == "content_publishing_limit"
