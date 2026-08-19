from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import Platform
from app.platforms.capabilities import all_manifests
from app.services import google as google_service


class QueryCounter:
    def __init__(self, session: AsyncSession) -> None:
        bind = session.get_bind()
        self.target = (
            getattr(bind, "sync_engine", None)
            or getattr(bind, "sync_connection", None)
            or bind
        )
        self.count = 0

    def _on_execute(self, *_args: object, **_kwargs: object) -> None:
        self.count += 1

    def __enter__(self) -> QueryCounter:
        event.listen(self.target, "before_cursor_execute", self._on_execute)
        return self

    def __exit__(self, *_exc: object) -> None:
        event.remove(self.target, "before_cursor_execute", self._on_execute)


CEILINGS = {
    "/api/v1/accounts": 30,
    "/api/v1/posts?limit=25": 25,
    "/api/v1/analytics/overview?range=30d": 25,
    "/api/v1/inbox?limit=25": 20,
    "/api/v1/posts/calendar": 20,
}


@pytest.mark.parametrize("path", list(CEILINGS), ids=lambda value: value.split("?")[0])
async def test_hot_endpoints_stay_under_query_ceiling(
    client: AsyncClient, owner: dict, session: AsyncSession, path: str
) -> None:
    for platform in list(Platform)[:5]:
        await client.post(f"/api/v1/accounts/mock/{platform.value}")

    for index in range(4):
        accounts = (await client.get("/api/v1/accounts")).json()
        await client.post(
            "/api/v1/posts",
            json={
                "title": f"Load {index}",
                "master_body": "body",
                "targets": [{"social_account_id": account["id"]} for account in accounts[:3]],
            },
        )

    with QueryCounter(session) as counter:
        response = await client.get(path)
    assert response.status_code == 200

    ceiling = CEILINGS[path]
    assert counter.count <= ceiling, (
        f"{path} issued {counter.count} queries against a ceiling of {ceiling}. "
        "This is the N+1 guard, raise the ceiling only with a reason."
    )


async def test_query_count_does_not_grow_with_row_count(
    client: AsyncClient, owner: dict, session: AsyncSession
) -> None:
    for platform in list(Platform)[:3]:
        await client.post(f"/api/v1/accounts/mock/{platform.value}")
    accounts = (await client.get("/api/v1/accounts")).json()

    async def create(count: int) -> None:
        for index in range(count):
            await client.post(
                "/api/v1/posts",
                json={
                    "title": f"Post {index}",
                    "master_body": "body",
                    "targets": [{"social_account_id": account["id"]} for account in accounts],
                },
            )

    await create(2)
    with QueryCounter(session) as small:
        await client.get("/api/v1/posts?limit=25")

    await create(8)
    with QueryCounter(session) as large:
        await client.get("/api/v1/posts?limit=25")

    assert large.count <= small.count + 2, (
        f"query count grew from {small.count} to {large.count} as rows grew, "
        "which is the signature of an N+1"
    )


async def test_secrets_never_appear_in_api_responses(
    client: AsyncClient, owner: dict
) -> None:
    await client.post("/api/v1/accounts/mock/instagram")

    for path in ("/api/v1/accounts", "/api/v1/settings", "/api/v1/settings/platforms"):
        body = (await client.get(path)).text
        assert "mock-access-" not in body, f"{path} leaked an access token"
        assert "mock-refresh-" not in body, f"{path} leaked a refresh token"
        assert "access_token" not in body
        assert "refresh_token" not in body


async def test_audit_log_redacts_sensitive_change_values(
    client: AsyncClient, owner: dict
) -> None:
    await client.post("/api/v1/accounts/mock/threads")
    entries = (await client.get("/api/v1/workspace/audit")).json()["items"]
    serialised = str(entries)
    assert "mock-access-" not in serialised
    assert "mock-refresh-" not in serialised


async def test_pagination_cursor_walks_without_repeats(
    client: AsyncClient, owner: dict
) -> None:
    await client.post("/api/v1/accounts/mock/threads")
    account = (await client.get("/api/v1/accounts")).json()[0]

    for index in range(7):
        await client.post(
            "/api/v1/posts",
            json={
                "title": f"Page {index}",
                "master_body": "body",
                "targets": [{"social_account_id": account["id"]}],
            },
        )

    seen: list[str] = []
    cursor: str | None = None
    for _ in range(5):
        query = "/api/v1/posts?limit=3" + (f"&cursor={cursor}" if cursor else "")
        page = (await client.get(query)).json()
        seen.extend(item["id"] for item in page["items"])
        cursor = page["next_cursor"]
        if not cursor:
            break

    assert len(seen) == 7
    assert len(set(seen)) == 7, "keyset pagination returned a duplicate row"


async def test_bad_cursor_is_rejected_cleanly(client: AsyncClient, owner: dict) -> None:
    response = await client.get("/api/v1/posts?cursor=not-a-real-cursor")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"


async def test_limit_is_clamped_not_rejected(client: AsyncClient, owner: dict) -> None:
    response = await client.get("/api/v1/posts?limit=100000")
    assert response.status_code == 200
    assert len(response.json()["items"]) <= 100, "the page size ceiling must be enforced"

    zero = await client.get("/api/v1/posts?limit=0")
    assert zero.status_code == 422


async def test_csv_bulk_import_dry_run(client: AsyncClient, owner: dict) -> None:
    await client.post("/api/v1/accounts/mock/instagram")
    await client.post("/api/v1/accounts/mock/x")

    future = (datetime.now(UTC) + timedelta(days=3)).strftime("%Y-%m-%d")
    csv_body = (
        "date,time,body,instagram,x\n"
        f"{future},09:30,Morning roast is ready,yes,\n"
        f"{future},17:00,Cold brew season starts now,,yes\n"
        ",,,yes,\n"
        f"not-a-date,09:00,Broken row,yes,\n"
    )

    response = await client.post(
        "/api/v1/google/bulk/csv?dry_run=true",
        files={"file": ("posts.csv", csv_body.encode(), "text/csv")},
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["dry_run"] is True
    assert body["would_create"] == 2
    assert len(body["rejected"]) == 2
    assert body["column_map"]["body"] == 2
    assert body["column_map"]["platform_instagram"] == 3
    assert len(body["preview"]) == 2


async def test_csv_bulk_import_creates_posts(client: AsyncClient, owner: dict) -> None:
    await client.post("/api/v1/accounts/mock/threads")

    future = (datetime.now(UTC) + timedelta(days=4)).strftime("%Y-%m-%d")
    csv_body = f"date,time,body,threads\n{future},11:00,Imported from a spreadsheet,yes\n"

    response = await client.post(
        "/api/v1/google/bulk/csv?dry_run=false",
        files={"file": ("posts.csv", csv_body.encode(), "text/csv")},
    )
    assert response.status_code == 200, response.text
    assert response.json()["created"] == 1

    posts = (await client.get("/api/v1/posts")).json()["items"]
    assert any(post["title"] == "Imported from a spreadsheet" for post in posts)


async def test_csv_without_a_body_column_is_refused(client: AsyncClient, owner: dict) -> None:
    response = await client.post(
        "/api/v1/google/bulk/csv",
        files={"file": ("bad.csv", b"date,instagram\n2026-09-01,yes\n", "text/csv")},
    )
    assert response.status_code == 422
    assert "body column" in response.json()["error"]["message"]


async def test_google_status_reports_unconfigured(client: AsyncClient, owner: dict) -> None:
    body = (await client.get("/api/v1/google/status")).json()
    assert body["configured"] is False
    assert body["connected"] is False
    assert "date" in body["column_keys"]
    assert "platform_instagram" in body["column_keys"]


def test_every_manifest_declares_the_fields_the_engine_reads() -> None:
    for platform, manifest in all_manifests().items():
        assert manifest.label, platform
        assert manifest.scopes, f"{platform.value} declares no scopes"
        assert manifest.publish.flow, platform
        assert manifest.color_slot is not None

        if manifest.publish.requires_target:
            assert manifest.publish.target_kind, (
                f"{platform.value} requires a target but names no target kind"
            )
        if manifest.conversations.human_only_outside_window:
            assert manifest.conversations.dm_window_hours is not None, (
                f"{platform.value} claims a human is required outside the window "
                "but declares no window length"
            )
        if manifest.conversations.private_reply:
            assert manifest.conversations.private_reply_max_comment_age_days is not None
        if manifest.cost.model == "per_action":
            assert manifest.cost.per_post_usd > 0
        if manifest.cost.model == "quota_units":
            assert manifest.cost.daily_quota_units > 0
            assert manifest.cost.quota_units_per_publish > 0
        if manifest.media.required:
            assert manifest.media.image or manifest.media.video


def test_column_inference_is_forgiving_about_header_wording() -> None:
    variants = [
        ["Date", "Body", "Instagram"],
        ["publish_date", "caption", "instagram"],
        ["scheduled_date", "message", "INSTAGRAM"],
        ["date", "content", "Instagram"],
    ]
    for header in variants:
        mapping = google_service.infer_column_map(header)
        assert "date" in mapping, header
        assert "body" in mapping, header
        assert "platform_instagram" in mapping, header
