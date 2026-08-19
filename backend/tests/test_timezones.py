from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, available_timezones

from httpx import AsyncClient

from app.core import timezones


async def test_catalogue_endpoint_exposes_every_zone(client: AsyncClient, owner: dict) -> None:
    response = await client.get("/api/v1/settings/timezones")
    assert response.status_code == 200
    body = response.json()

    names = {zone["name"] for zone in body["zones"]}
    assert names == available_timezones(), "the endpoint must not filter the tz database"
    assert body["summary"]["total"] == len(names)
    assert body["summary"]["total"] >= 590
    assert body["summary"]["database_version"]
    assert body["current"]["name"] == "Europe/Madrid"


async def test_catalogue_includes_the_awkward_zones(client: AsyncClient, owner: dict) -> None:
    body = (await client.get("/api/v1/settings/timezones")).json()
    lookup = {zone["name"]: zone for zone in body["zones"]}

    assert lookup["Asia/Kathmandu"]["offset_label"] == "UTC+05:45"
    assert lookup["Asia/Kolkata"]["offset_label"] == "UTC+05:30"
    assert lookup["Pacific/Kiritimati"]["offset_label"] == "UTC+14:00"
    assert lookup["Etc/GMT+12"]["offset_label"] == "UTC-12:00"
    assert lookup["Pacific/Chatham"]["offset_label"] in {"UTC+12:45", "UTC+13:45"}

    assert lookup["EST"]["is_legacy"] is True
    assert lookup["Europe/Madrid"]["is_legacy"] is False


async def test_workspace_accepts_any_valid_zone(client: AsyncClient, owner: dict) -> None:
    for zone in ("Pacific/Kiritimati", "Asia/Kathmandu", "America/Argentina/Ushuaia", "UTC"):
        response = await client.patch("/api/v1/workspace", json={"timezone": zone})
        assert response.status_code == 200, f"{zone}: {response.text}"
        assert response.json()["timezone"] == zone


async def test_workspace_rejects_an_invalid_zone(client: AsyncClient, owner: dict) -> None:
    response = await client.patch("/api/v1/workspace", json={"timezone": "Mars/Olympus"})
    assert response.status_code == 422
    assert response.json()["error"]["details"]["field"] == "timezone"

    unchanged = (await client.get("/api/v1/workspace")).json()
    assert unchanged["timezone"] != "Mars/Olympus"


async def test_scheduling_stores_the_instant_not_the_wall_clock(
    client: AsyncClient, owner: dict
) -> None:
    await client.patch("/api/v1/workspace", json={"timezone": "Asia/Kolkata"})
    account = (await client.post("/api/v1/accounts/mock/threads")).json()

    wall_clock = datetime.now(ZoneInfo("Asia/Kolkata")) + timedelta(days=2)
    wall_clock = wall_clock.replace(hour=9, minute=30, second=0, microsecond=0)
    instant = wall_clock.astimezone(UTC)

    post = (
        await client.post(
            "/api/v1/posts",
            json={
                "title": "Timezone",
                "master_body": "body",
                "timezone": "Asia/Kolkata",
                "targets": [{"social_account_id": account["id"]}],
            },
        )
    ).json()

    scheduled = await client.post(
        f"/api/v1/posts/{post['id']}/schedule",
        json={"scheduled_at": instant.isoformat()},
    )
    assert scheduled.status_code == 200, scheduled.text

    stored = datetime.fromisoformat(scheduled.json()["scheduled_at"])
    assert stored.astimezone(UTC) == instant
    assert stored.astimezone(ZoneInfo("Asia/Kolkata")).hour == 9
    assert stored.astimezone(ZoneInfo("Asia/Kolkata")).minute == 30

    assert stored.astimezone(UTC).hour == 4, (
        "09:30 in Kolkata is 04:00 UTC. Storing the wall clock instead of the instant would "
        "publish five and a half hours late."
    )


async def test_best_times_are_reported_in_the_workspace_zone(
    client: AsyncClient, owner: dict
) -> None:
    await client.patch("/api/v1/workspace", json={"timezone": "Pacific/Auckland"})
    body = (await client.get("/api/v1/analytics/best-times")).json()
    assert body["timezone"] == "Pacific/Auckland"
    assert "aggregation" in body["method"]


def test_offset_formatting_covers_partial_hours() -> None:
    assert timezones.format_offset(0) == "UTC+00:00"
    assert timezones.format_offset(345) == "UTC+05:45"
    assert timezones.format_offset(-570) == "UTC-09:30"
    assert timezones.format_offset(840) == "UTC+14:00"
    assert timezones.format_offset(-720) == "UTC-12:00"


def test_dst_is_reflected_in_the_description() -> None:
    described = timezones.describe("Europe/Madrid")
    assert described["offset_minutes"] in {60, 120}
    assert described["abbreviation"] in {"CET", "CEST"}
    assert (described["offset_minutes"] == 120) == described["is_dst"]


def test_every_zone_in_the_catalogue_can_be_loaded() -> None:
    for zone in timezones.catalogue():
        assert ZoneInfo(str(zone["name"])) is not None
        assert isinstance(zone["offset_minutes"], int)
        assert zone["offset_label"].startswith("UTC")
