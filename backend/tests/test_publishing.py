from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.content import PostTarget
from app.models.enums import MediaKind, MediaSource, Platform, TargetStatus
from app.models.media import MediaAsset
from app.models.telemetry import PublishAttempt
from app.services import publishing as publishing_service

REQUIRES_MEDIA = {
    Platform.INSTAGRAM,
    Platform.TIKTOK,
    Platform.YOUTUBE,
    Platform.PINTEREST,
}
VIDEO_ONLY = {Platform.YOUTUBE, Platform.TIKTOK}

PLATFORM_OPTIONS: dict[Platform, dict] = {
    Platform.LINKEDIN: {"visibility": "PUBLIC", "author_type": "organization"},
    Platform.YOUTUBE: {"privacy_status": "unlisted", "made_for_kids": False},
    Platform.TIKTOK: {"privacy_level": "SELF_ONLY"},
    Platform.REDDIT: {"subreddit": "r/coffee"},
}


async def _make_asset(session: AsyncSession, workspace_id: uuid.UUID, kind: MediaKind) -> MediaAsset:
    checksum = uuid.uuid4().hex * 2
    asset = MediaAsset(
        workspace_id=workspace_id,
        source=MediaSource.UPLOAD,
        kind=kind,
        filename="clip.mp4" if kind is MediaKind.VIDEO else "photo.jpg",
        storage_key=f"{workspace_id}/test/{checksum[:16]}",
        mime_type="video/mp4" if kind is MediaKind.VIDEO else "image/jpeg",
        byte_size=2_000_000,
        checksum_sha256=checksum[:64],
        width=1080,
        height=1080,
        duration_ms=20_000 if kind is MediaKind.VIDEO else None,
        aspect_ratio=1.0,
        alt_text="test asset",
        public_url="https://cdn.example.invalid/test.jpg",
        public_url_expires_at=datetime.now(UTC) + timedelta(days=30),
    )
    session.add(asset)
    await session.flush()
    return asset


async def _connect_all(client: AsyncClient) -> dict[str, dict]:
    accounts: dict[str, dict] = {}
    for platform in Platform:
        response = await client.post(f"/api/v1/accounts/mock/{platform.value}")
        assert response.status_code == 200, response.text
        accounts[platform.value] = response.json()
    return accounts


async def _build_targets(
    session: AsyncSession, accounts: dict[str, dict], workspace_id: uuid.UUID
) -> list[dict]:
    image = await _make_asset(session, workspace_id, MediaKind.IMAGE)
    video = await _make_asset(session, workspace_id, MediaKind.VIDEO)

    targets = []
    for platform in Platform:
        account = accounts[platform.value]
        media_ids: list[str] = []
        if platform in VIDEO_ONLY:
            media_ids = [str(video.id)]
        elif platform in REQUIRES_MEDIA:
            media_ids = [str(image.id)]

        options = dict(PLATFORM_OPTIONS.get(platform, {}))
        target_id = None
        if account["targets"]:
            target_id = account["targets"][0]["id"]

        targets.append(
            {
                "social_account_id": account["id"],
                "media_ids": media_ids,
                "platform_options": options,
                "platform_target_id": target_id,
            }
        )
    return targets


async def test_preflight_blocks_instagram_without_media(
    client: AsyncClient, owner: dict, session: AsyncSession
) -> None:
    accounts = await _connect_all(client)

    created = await client.post(
        "/api/v1/posts",
        json={
            "title": "Morning roast",
            "master_body": "A short caption",
            "targets": [{"social_account_id": accounts["instagram"]["id"]}],
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()

    target = body["targets"][0]
    codes = {issue["code"] for issue in target["issues"]}
    assert "media_required" in codes
    assert target["blocking_count"] >= 1


async def test_full_publish_across_nine_platforms(
    client: AsyncClient, owner: dict, session: AsyncSession
) -> None:
    workspace_id = uuid.UUID(owner["workspaces"][0]["workspace"]["id"])
    accounts = await _connect_all(client)
    targets = await _build_targets(session, accounts, workspace_id)

    created = await client.post(
        "/api/v1/posts",
        json={
            "title": "Nine platform launch",
            "master_body": "The Huila lot landed this morning.",
            "targets": targets,
        },
    )
    assert created.status_code == 201, created.text
    post = created.json()
    assert len(post["targets"]) == 9

    blocking = {
        t["platform"]: [i for i in t["issues"] if i["severity"] == "error"]
        for t in post["targets"]
    }
    assert not any(blocking.values()), blocking

    approved = await client.post(
        f"/api/v1/posts/{post['id']}/decision", json={"action": "approved"}
    )
    assert approved.status_code == 200, approved.text

    when = (datetime.now(UTC) + timedelta(seconds=2)).isoformat()
    scheduled = await client.post(
        f"/api/v1/posts/{post['id']}/schedule", json={"scheduled_at": when}
    )
    assert scheduled.status_code == 200, scheduled.text
    assert scheduled.json()["status"] == "scheduled"
    assert all(t["status"] == "scheduled" for t in scheduled.json()["targets"])

    await session.execute(
        PostTarget.__table__.update()
        .where(PostTarget.post_id == uuid.UUID(post["id"]))
        .values(scheduled_at=datetime.now(UTC) - timedelta(seconds=1))
    )

    claimed = await publishing_service.claim_due(session)
    assert len(claimed) == 9

    for target_id in claimed:
        result = await publishing_service.publish_target(session, target_id)
        assert result["status"] == "published", result

    final = (await client.get(f"/api/v1/posts/{post['id']}")).json()
    assert final["status"] == "published"
    assert all(t["status"] == "published" for t in final["targets"])
    assert all(t["external_post_id"] for t in final["targets"])
    assert all(t["permalink"] for t in final["targets"])

    external_ids = {t["external_post_id"] for t in final["targets"]}
    assert len(external_ids) == 9


async def test_claim_is_exclusive(
    client: AsyncClient, owner: dict, session: AsyncSession
) -> None:
    workspace_id = uuid.UUID(owner["workspaces"][0]["workspace"]["id"])
    accounts = await _connect_all(client)
    targets = await _build_targets(session, accounts, workspace_id)

    post = (
        await client.post(
            "/api/v1/posts",
            json={"title": "Claim test", "master_body": "body", "targets": targets},
        )
    ).json()
    await client.post(f"/api/v1/posts/{post['id']}/decision", json={"action": "approved"})
    await client.post(
        f"/api/v1/posts/{post['id']}/schedule",
        json={"scheduled_at": (datetime.now(UTC) + timedelta(seconds=2)).isoformat()},
    )
    await session.execute(
        PostTarget.__table__.update()
        .where(PostTarget.post_id == uuid.UUID(post["id"]))
        .values(scheduled_at=datetime.now(UTC) - timedelta(seconds=1))
    )

    first = await publishing_service.claim_due(session)
    second = await publishing_service.claim_due(session)

    assert len(first) == 9
    assert second == [], "a second claimer must not re-claim rows already in flight"
    assert not set(first) & set(second)


async def test_republish_is_a_no_op_when_already_published(
    client: AsyncClient, owner: dict, session: AsyncSession
) -> None:
    accounts = await _connect_all(client)

    post = (
        await client.post(
            "/api/v1/posts",
            json={
                "title": "Idempotency",
                "master_body": "body",
                "targets": [{"social_account_id": accounts["threads"]["id"]}],
            },
        )
    ).json()
    await client.post(f"/api/v1/posts/{post['id']}/decision", json={"action": "approved"})
    await client.post(
        f"/api/v1/posts/{post['id']}/schedule",
        json={"scheduled_at": (datetime.now(UTC) + timedelta(seconds=2)).isoformat()},
    )
    await session.execute(
        PostTarget.__table__.update()
        .where(PostTarget.post_id == uuid.UUID(post["id"]))
        .values(scheduled_at=datetime.now(UTC) - timedelta(seconds=1))
    )

    [target_id] = await publishing_service.claim_due(session)
    first = await publishing_service.publish_target(session, target_id)
    assert first["status"] == "published"

    await session.execute(
        PostTarget.__table__.update()
        .where(PostTarget.id == target_id)
        .values(status=TargetStatus.PUBLISHING)
    )
    session.expire_all()
    replay = await publishing_service.publish_target(session, target_id)
    assert replay["status"] == "already_published"
    assert replay["external_post_id"] == first["external_post_id"]

    attempts = await session.scalar(
        select(func.count())
        .select_from(PublishAttempt)
        .where(PublishAttempt.post_target_id == target_id)
    )
    assert attempts == 1, "a replay must not create a second publish attempt"


async def test_unclaimed_target_is_not_published(
    client: AsyncClient, owner: dict, session: AsyncSession
) -> None:
    accounts = await _connect_all(client)
    post = (
        await client.post(
            "/api/v1/posts",
            json={
                "title": "Unclaimed",
                "master_body": "body",
                "targets": [{"social_account_id": accounts["facebook"]["id"]}],
            },
        )
    ).json()
    target_id = uuid.UUID(post["targets"][0]["id"])

    result = await publishing_service.publish_target(session, target_id)
    assert result["status"] == "not_claimed"


async def test_x_budget_guard_defers_instead_of_failing(
    client: AsyncClient, owner: dict, session: AsyncSession, monkeypatch
) -> None:
    from app.core.config import settings

    monkeypatch.setattr(settings, "x_monthly_budget_usd", 0.001)

    accounts = await _connect_all(client)
    post = (
        await client.post(
            "/api/v1/posts",
            json={
                "title": "Budget",
                "master_body": "Read more at https://example.com",
                "targets": [{"social_account_id": accounts["x"]["id"]}],
            },
        )
    ).json()
    await client.post(f"/api/v1/posts/{post['id']}/decision", json={"action": "approved"})
    await client.post(
        f"/api/v1/posts/{post['id']}/schedule",
        json={"scheduled_at": (datetime.now(UTC) + timedelta(seconds=2)).isoformat()},
    )
    await session.execute(
        PostTarget.__table__.update()
        .where(PostTarget.post_id == uuid.UUID(post["id"]))
        .values(scheduled_at=datetime.now(UTC) - timedelta(seconds=1))
    )

    [target_id] = await publishing_service.claim_due(session)
    result = await publishing_service.publish_target(session, target_id)

    assert result["status"] == "deferred"
    assert "budget" in result["reason"].lower()
    assert result["detail"]["post_cost_usd"] == 0.20

    target = await session.get(PostTarget, target_id)
    assert target.status is TargetStatus.SCHEDULED
    assert target.defer_reason
    assert target.next_attempt_at is not None
    assert target.attempt_count == 0, "a deferral must not burn a retry attempt"


async def test_transient_failure_retries_with_backoff(
    client: AsyncClient, owner: dict, session: AsyncSession, monkeypatch
) -> None:
    from app.models.enums import ErrorClass
    from app.platforms import registry
    from app.platforms.base import PlatformError

    accounts = await _connect_all(client)
    adapter = registry.adapter_for(Platform.FACEBOOK)

    async def boom(token, job):
        raise PlatformError(
            "upstream exploded", error_class=ErrorClass.TRANSIENT, http_status=503
        )

    monkeypatch.setattr(adapter, "publish", boom)

    post = (
        await client.post(
            "/api/v1/posts",
            json={
                "title": "Retry",
                "master_body": "body",
                "targets": [
                    {
                        "social_account_id": accounts["facebook"]["id"],
                        "platform_target_id": accounts["facebook"]["targets"][0]["id"],
                    }
                ],
            },
        )
    ).json()
    await client.post(f"/api/v1/posts/{post['id']}/decision", json={"action": "approved"})
    await client.post(
        f"/api/v1/posts/{post['id']}/schedule",
        json={"scheduled_at": (datetime.now(UTC) + timedelta(seconds=2)).isoformat()},
    )
    await session.execute(
        PostTarget.__table__.update()
        .where(PostTarget.post_id == uuid.UUID(post["id"]))
        .values(scheduled_at=datetime.now(UTC) - timedelta(seconds=1))
    )

    [target_id] = await publishing_service.claim_due(session)
    result = await publishing_service.publish_target(session, target_id)

    assert result["status"] == "retrying"
    assert result["attempt"] == 1

    target = await session.get(PostTarget, target_id)
    assert target.status is TargetStatus.SCHEDULED
    assert target.next_attempt_at > datetime.now(UTC)
    assert target.last_error_message == "upstream exploded"

    attempts = (
        await session.scalars(
            select(PublishAttempt).where(PublishAttempt.post_target_id == target_id)
        )
    ).all()
    assert len(attempts) == 1
    assert attempts[0].succeeded is False
    assert attempts[0].http_status == 503
    assert attempts[0].error_class.value == "transient"


async def test_validation_failure_is_terminal(
    client: AsyncClient, owner: dict, session: AsyncSession
) -> None:
    accounts = await _connect_all(client)

    post = (
        await client.post(
            "/api/v1/posts",
            json={
                "title": "Too long",
                "master_body": "x" * 400,
                "targets": [{"social_account_id": accounts["x"]["id"]}],
            },
        )
    ).json()
    target = post["targets"][0]
    assert "text_too_long" in {i["code"] for i in target["issues"]}

    await client.post(f"/api/v1/posts/{post['id']}/decision", json={"action": "approved"})
    blocked = await client.post(
        f"/api/v1/posts/{post['id']}/schedule",
        json={"scheduled_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat()},
    )
    assert blocked.status_code == 422
    assert blocked.json()["error"]["code"] == "validation_failed"


async def test_stalled_lease_is_reclaimed(
    client: AsyncClient, owner: dict, session: AsyncSession
) -> None:
    accounts = await _connect_all(client)
    post = (
        await client.post(
            "/api/v1/posts",
            json={
                "title": "Stalled",
                "master_body": "body",
                "targets": [{"social_account_id": accounts["threads"]["id"]}],
            },
        )
    ).json()
    await client.post(f"/api/v1/posts/{post['id']}/decision", json={"action": "approved"})
    await client.post(
        f"/api/v1/posts/{post['id']}/schedule",
        json={"scheduled_at": (datetime.now(UTC) + timedelta(seconds=2)).isoformat()},
    )
    await session.execute(
        PostTarget.__table__.update()
        .where(PostTarget.post_id == uuid.UUID(post["id"]))
        .values(scheduled_at=datetime.now(UTC) - timedelta(seconds=1))
    )

    [target_id] = await publishing_service.claim_due(session)
    await session.execute(
        PostTarget.__table__.update()
        .where(PostTarget.id == target_id)
        .values(claimed_at=datetime.now(UTC) - timedelta(hours=2))
    )

    assert await publishing_service.claim_due(session) == []
    reclaimed = await publishing_service.reclaim_stalled(session)
    assert reclaimed == 1
    assert await publishing_service.claim_due(session) == [target_id]


async def test_optimistic_concurrency_rejects_stale_write(
    client: AsyncClient, owner: dict
) -> None:
    accounts = await _connect_all(client)
    post = (
        await client.post(
            "/api/v1/posts",
            json={
                "title": "Autosave",
                "master_body": "first",
                "targets": [{"social_account_id": accounts["threads"]["id"]}],
            },
        )
    ).json()
    assert post["version"] == 1

    ok = await client.patch(
        f"/api/v1/posts/{post['id']}", json={"version": 1, "master_body": "second"}
    )
    assert ok.status_code == 200
    assert ok.json()["version"] == 2

    stale = await client.patch(
        f"/api/v1/posts/{post['id']}", json={"version": 1, "master_body": "third"}
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "stale_version"


async def test_editing_an_approved_post_resets_approval(
    client: AsyncClient, owner: dict
) -> None:
    accounts = await _connect_all(client)
    post = (
        await client.post(
            "/api/v1/posts",
            json={
                "title": "Approval reset",
                "master_body": "original",
                "targets": [{"social_account_id": accounts["threads"]["id"]}],
            },
        )
    ).json()
    approved = (
        await client.post(
            f"/api/v1/posts/{post['id']}/decision", json={"action": "approved"}
        )
    ).json()
    assert approved["status"] == "approved"
    assert approved["approved_by_id"]

    edited = (
        await client.patch(
            f"/api/v1/posts/{post['id']}",
            json={"version": approved["version"], "master_body": "changed after approval"},
        )
    ).json()
    assert edited["status"] == "draft"
    assert edited["approved_by_id"] is None


async def test_scheduling_in_the_past_is_rejected(client: AsyncClient, owner: dict) -> None:
    accounts = await _connect_all(client)
    post = (
        await client.post(
            "/api/v1/posts",
            json={
                "title": "Past",
                "master_body": "body",
                "targets": [{"social_account_id": accounts["threads"]["id"]}],
            },
        )
    ).json()
    await client.post(f"/api/v1/posts/{post['id']}/decision", json={"action": "approved"})

    response = await client.post(
        f"/api/v1/posts/{post['id']}/schedule",
        json={"scheduled_at": (datetime.now(UTC) - timedelta(hours=1)).isoformat()},
    )
    assert response.status_code == 422
    assert "past" in response.json()["error"]["message"].lower()


async def test_calendar_returns_colour_slots(
    client: AsyncClient, owner: dict, session: AsyncSession
) -> None:
    workspace_id = uuid.UUID(owner["workspaces"][0]["workspace"]["id"])
    accounts = await _connect_all(client)
    targets = await _build_targets(session, accounts, workspace_id)

    post = (
        await client.post(
            "/api/v1/posts",
            json={"title": "Calendar", "master_body": "body", "targets": targets},
        )
    ).json()
    await client.post(f"/api/v1/posts/{post['id']}/decision", json={"action": "approved"})
    await client.post(
        f"/api/v1/posts/{post['id']}/schedule",
        json={"scheduled_at": (datetime.now(UTC) + timedelta(days=1)).isoformat()},
    )

    items = (await client.get("/api/v1/posts/calendar")).json()
    assert len(items) == 9
    slots = {item["platform"]: item["color_slot"] for item in items}
    assert len(set(slots.values())) == 9


async def test_publish_job_receives_the_platform_external_id_not_the_database_uuid(
    client: AsyncClient, owner: dict, session: AsyncSession
) -> None:
    accounts = await _connect_all(client)
    facebook = accounts["facebook"]
    row = facebook["targets"][0]

    post = (
        await client.post(
            "/api/v1/posts",
            json={
                "title": "External id check",
                "master_body": "body",
                "targets": [
                    {
                        "social_account_id": facebook["id"],
                        "platform_target_id": row["id"],
                    }
                ],
            },
        )
    ).json()
    await client.post(f"/api/v1/posts/{post['id']}/decision", json={"action": "approved"})
    await client.post(
        f"/api/v1/posts/{post['id']}/schedule",
        json={"scheduled_at": (datetime.now(UTC) + timedelta(seconds=2)).isoformat()},
    )
    await session.execute(
        PostTarget.__table__.update()
        .where(PostTarget.post_id == uuid.UUID(post["id"]))
        .values(scheduled_at=datetime.now(UTC) - timedelta(seconds=1))
    )

    [target_id] = await publishing_service.claim_due(session)
    target = await publishing_service._load_target(session, target_id)
    assert target is not None

    resolved = await publishing_service._platform_target_external_id(session, target)

    assert resolved == row["external_id"], (
        "adapters use publish_target_id as the platform's own id, so a Facebook page id, "
        "Pinterest board id or subreddit name must be sent, never our internal row uuid"
    )
    assert resolved != str(target.platform_target_id)
