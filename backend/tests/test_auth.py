from __future__ import annotations

from httpx import AsyncClient

REGISTER = {
    "email": "founder@example.com",
    "full_name": "Grace Founder",
    "password": "correct-horse-9-battery",
    "workspace_name": "Northwind Media",
}


async def test_register_creates_owner_membership(client: AsyncClient) -> None:
    response = await client.post("/api/v1/auth/register", json=REGISTER)
    assert response.status_code == 201, response.text
    body = response.json()

    assert body["user"]["email"] == "founder@example.com"
    assert len(body["workspaces"]) == 1
    assert body["workspaces"][0]["role"] == "owner"
    assert body["workspaces"][0]["workspace"]["slug"] == "northwind-media"
    assert "workspace:delete" in body["permissions"]
    assert client.cookies.get("sa_session")


async def test_register_rejects_duplicate_email(client: AsyncClient) -> None:
    await client.post("/api/v1/auth/register", json=REGISTER)
    duplicate = await client.post("/api/v1/auth/register", json=REGISTER)
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "conflict"


async def test_register_rejects_weak_password(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/auth/register", json={**REGISTER, "password": "1234567890123"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"


async def test_login_and_session(client: AsyncClient) -> None:
    await client.post("/api/v1/auth/register", json=REGISTER)
    client.cookies.clear()

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "FOUNDER@Example.com ", "password": REGISTER["password"]},
    )
    assert login.status_code == 200, login.text

    session = await client.get("/api/v1/auth/session")
    assert session.status_code == 200
    assert session.json()["user"]["email"] == "founder@example.com"


async def test_login_rejects_bad_password(client: AsyncClient) -> None:
    await client.post("/api/v1/auth/register", json=REGISTER)
    client.cookies.clear()

    response = await client.post(
        "/api/v1/auth/login", json={"email": REGISTER["email"], "password": "not-the-password-1"}
    )
    assert response.status_code == 401
    assert response.json()["error"]["message"] == "Invalid email or password"


async def test_login_unknown_email_is_indistinguishable(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/auth/login", json={"email": "nobody@example.com", "password": "whatever-123"}
    )
    assert response.status_code == 401
    assert response.json()["error"]["message"] == "Invalid email or password"


async def test_session_requires_cookie(client: AsyncClient) -> None:
    client.cookies.clear()
    response = await client.get("/api/v1/auth/session")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


async def test_logout_invalidates_session(client: AsyncClient) -> None:
    await client.post("/api/v1/auth/register", json=REGISTER)
    assert (await client.get("/api/v1/auth/session")).status_code == 200

    logout = await client.post("/api/v1/auth/logout")
    assert logout.status_code == 200

    assert (await client.get("/api/v1/auth/session")).status_code == 401


async def test_stolen_cookie_stops_working_after_logout(client: AsyncClient) -> None:
    await client.post("/api/v1/auth/register", json=REGISTER)
    stolen = client.cookies.get("sa_session")

    await client.post("/api/v1/auth/logout")
    client.cookies.set("sa_session", stolen)

    assert (await client.get("/api/v1/auth/session")).status_code == 401


async def test_workspace_scoping_rejects_foreign_workspace(client: AsyncClient) -> None:
    first = await client.post("/api/v1/auth/register", json=REGISTER)
    foreign_id = first.json()["workspaces"][0]["workspace"]["id"]

    client.cookies.clear()
    await client.post(
        "/api/v1/auth/register",
        json={
            "email": "outsider@example.com",
            "full_name": "Outsider",
            "password": "correct-horse-9-battery",
            "workspace_name": "Other Co",
        },
    )

    response = await client.get(
        "/api/v1/workspace", headers={"x-workspace-id": foreign_id}
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


async def test_slug_collision_gets_suffixed(client: AsyncClient) -> None:
    await client.post("/api/v1/auth/register", json=REGISTER)
    client.cookies.clear()

    second = await client.post(
        "/api/v1/auth/register",
        json={**REGISTER, "email": "second@example.com"},
    )
    assert second.status_code == 201
    assert second.json()["workspaces"][0]["workspace"]["slug"] == "northwind-media-2"


async def _invite_teammate(client: AsyncClient, email: str) -> str:
    invite = await client.post(
        "/api/v1/workspace/invitations", json={"email": email, "role": "editor"}
    )
    assert invite.status_code == 201, invite.text
    token = invite.json()["accept_token"]

    owner_cookies = dict(client.cookies)
    client.cookies.clear()
    accepted = await client.post(
        "/api/v1/auth/invitations/accept",
        json={"token": token, "full_name": "Ivy Editor", "password": "correct-horse-9-battery"},
    )
    assert accepted.status_code == 200, accepted.text
    teammate_id = accepted.json()["user"]["id"]

    client.cookies.clear()
    for name, value in owner_cookies.items():
        client.cookies.set(name, value)
    return teammate_id


async def test_impersonation_round_trip(client: AsyncClient) -> None:
    await client.post("/api/v1/auth/register", json=REGISTER)
    teammate_id = await _invite_teammate(client, "ivy@example.com")

    started = await client.post(f"/api/v1/auth/impersonate/{teammate_id}")
    assert started.status_code == 200, started.text
    body = started.json()
    assert body["user"]["email"] == "ivy@example.com"
    assert body["impersonating"]["email"] == REGISTER["email"]
    assert "workspace:delete" not in body["permissions"]

    stopped = await client.post("/api/v1/auth/impersonate/stop")
    assert stopped.status_code == 200, stopped.text
    restored = stopped.json()
    assert restored["user"]["email"] == REGISTER["email"]
    assert restored["impersonating"] is None
    assert "workspace:delete" in restored["permissions"]


async def test_impersonation_stop_is_not_shadowed_by_user_id_route(client: AsyncClient) -> None:
    await client.post("/api/v1/auth/register", json=REGISTER)

    response = await client.post("/api/v1/auth/impersonate/stop")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


async def test_impersonation_refuses_to_nest(client: AsyncClient) -> None:
    await client.post("/api/v1/auth/register", json=REGISTER)
    teammate_id = await _invite_teammate(client, "ivy@example.com")

    await client.post(f"/api/v1/auth/impersonate/{teammate_id}")
    again = await client.post(f"/api/v1/auth/impersonate/{teammate_id}")
    assert again.status_code in {403, 409}
