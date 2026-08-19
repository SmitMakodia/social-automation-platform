from __future__ import annotations

from httpx import AsyncClient

from app.models.enums import Platform


async def test_capabilities_cover_every_platform(client: AsyncClient, owner: dict) -> None:
    response = await client.get("/api/v1/accounts/capabilities")
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 9
    assert {entry["platform"] for entry in body} == {p.value for p in Platform}

    instagram = next(e for e in body if e["platform"] == "instagram")
    assert instagram["media"]["requires_public_url"] is True
    assert instagram["text"]["links_clickable"] is False
    assert instagram["using_mock"] is True
    assert instagram["missing_env"]

    x_entry = next(e for e in body if e["platform"] == "x")
    assert x_entry["cost_model"] == "per_action"
    assert x_entry["cost_per_link_post_usd"] == 0.20


async def test_color_slots_are_unique_across_platforms(client: AsyncClient, owner: dict) -> None:
    body = (await client.get("/api/v1/accounts/capabilities")).json()
    slots = [entry["color_slot"] for entry in body]
    assert len(set(slots)) == len(slots)


async def test_connect_start_returns_mock_consent_url(client: AsyncClient, owner: dict) -> None:
    response = await client.post("/api/v1/accounts/connect/instagram")
    assert response.status_code == 200
    body = response.json()
    assert body["using_mock"] is True
    assert "mock-consent" in body["authorize_url"]
    assert "state=" in body["authorize_url"]


async def test_full_mock_oauth_round_trip(client: AsyncClient, owner: dict) -> None:
    start = (await client.post("/api/v1/accounts/connect/facebook")).json()
    state = start["authorize_url"].split("state=")[1].split("&")[0]

    consent = await client.get(f"/api/v1/oauth/facebook/mock-consent?state={state}")
    assert consent.status_code == 200
    assert "Simulated Facebook Page consent" in consent.text

    callback = await client.get(
        f"/api/v1/oauth/facebook/callback?state={state}&code=mock-authorization-code"
    )
    assert callback.status_code == 303
    assert "connected=facebook" in callback.headers["location"]

    accounts = (await client.get("/api/v1/accounts")).json()
    assert len(accounts) == 1
    assert accounts[0]["platform"] == "facebook"
    assert accounts[0]["health"] == "healthy"
    assert accounts[0]["is_mock"] is True
    assert accounts[0]["token_state"] == "valid"
    assert [t["kind"] for t in accounts[0]["targets"]] == ["page", "page"]


async def test_oauth_state_is_single_use(client: AsyncClient, owner: dict) -> None:
    start = (await client.post("/api/v1/accounts/connect/linkedin")).json()
    state = start["authorize_url"].split("state=")[1].split("&")[0]

    first = await client.get(
        f"/api/v1/oauth/linkedin/callback?state={state}&code=mock-authorization-code"
    )
    assert "connected=linkedin" in first.headers["location"]

    replay = await client.get(
        f"/api/v1/oauth/linkedin/callback?state={state}&code=mock-authorization-code"
    )
    assert "error=" in replay.headers["location"]


async def test_oauth_rejects_unknown_state(client: AsyncClient, owner: dict) -> None:
    response = await client.get(
        "/api/v1/oauth/x/callback?state=never-issued&code=whatever"
    )
    assert response.status_code == 303
    assert "error=" in response.headers["location"]


async def test_connect_all_nine_mock_accounts(client: AsyncClient, owner: dict) -> None:
    for platform in Platform:
        response = await client.post(f"/api/v1/accounts/mock/{platform.value}")
        assert response.status_code == 200, f"{platform.value}: {response.text}"

    accounts = (await client.get("/api/v1/accounts")).json()
    assert len(accounts) == 9
    assert {a["platform"] for a in accounts} == {p.value for p in Platform}
    assert all(a["health"] == "healthy" for a in accounts)


async def test_reconnecting_updates_rather_than_duplicates(client: AsyncClient, owner: dict) -> None:
    first = (await client.post("/api/v1/accounts/mock/pinterest")).json()
    second = (await client.post("/api/v1/accounts/mock/pinterest")).json()

    assert first["id"] == second["id"]
    accounts = (await client.get("/api/v1/accounts")).json()
    assert len([a for a in accounts if a["platform"] == "pinterest"]) == 1


async def test_health_check_reports_quota(client: AsyncClient, owner: dict) -> None:
    account = (await client.post("/api/v1/accounts/mock/instagram")).json()
    response = await client.post(f"/api/v1/accounts/{account['id']}/health")
    assert response.status_code == 200
    body = response.json()
    assert body["health"] == "healthy"
    assert body["token_state"] == "valid"
    assert body["quota"]["bucket"] == "daily_publish"
    assert body["quota"]["quota"] == 25
    assert body["quota"]["detail"]["dynamic"] is True


async def test_disconnect_keeps_the_account_row(client: AsyncClient, owner: dict) -> None:
    account = (await client.post("/api/v1/accounts/mock/threads")).json()

    response = await client.delete(f"/api/v1/accounts/{account['id']}")
    assert response.status_code == 200

    accounts = (await client.get("/api/v1/accounts")).json()
    remaining = next(a for a in accounts if a["id"] == account["id"])
    assert remaining["is_enabled"] is False
    assert remaining["health"] == "revoked"
    assert remaining["token_state"] == "missing"
    assert remaining["granted_scopes"] == []


async def test_purge_removes_an_account_with_no_history(client: AsyncClient, owner: dict) -> None:
    account = (await client.post("/api/v1/accounts/mock/reddit")).json()
    response = await client.delete(f"/api/v1/accounts/{account['id']}?purge=true")
    assert response.status_code == 200

    accounts = (await client.get("/api/v1/accounts")).json()
    assert all(a["id"] != account["id"] for a in accounts)


async def test_accounts_are_workspace_scoped(client: AsyncClient, owner: dict) -> None:
    await client.post("/api/v1/accounts/mock/x")
    assert len((await client.get("/api/v1/accounts")).json()) == 1

    client.cookies.clear()
    await client.post(
        "/api/v1/auth/register",
        json={
            "email": "other@example.com",
            "full_name": "Other",
            "password": "correct-horse-9-battery",
            "workspace_name": "Other Workspace",
        },
    )
    assert (await client.get("/api/v1/accounts")).json() == []


async def test_viewer_cannot_connect_accounts(client: AsyncClient, owner: dict) -> None:
    invite = (
        await client.post(
            "/api/v1/workspace/invitations", json={"email": "viewer@example.com", "role": "viewer"}
        )
    ).json()

    client.cookies.clear()
    accepted = await client.post(
        "/api/v1/auth/invitations/accept",
        json={
            "token": invite["accept_token"],
            "full_name": "Vera Viewer",
            "password": "correct-horse-9-battery",
        },
    )
    assert accepted.status_code == 200
    assert accepted.json()["workspaces"][0]["role"] == "viewer"

    assert (await client.get("/api/v1/accounts")).status_code == 200

    blocked = await client.post("/api/v1/accounts/mock/instagram")
    assert blocked.status_code == 403
    assert blocked.json()["error"]["details"]["required_permission"] == "account:manage"
