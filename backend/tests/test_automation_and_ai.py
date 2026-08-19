from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversations import Conversation, Message
from app.models.enums import (
    ConversationKind,
    MessageDirection,
    Platform,
    SentBy,
)

PRICE_FLOW = {
    "nodes": [
        {"id": "t", "type": "trigger", "kind": "comment_created"},
        {
            "id": "kw",
            "type": "condition",
            "kind": "keyword",
            "config": {"keywords": ["price", "cost"]},
        },
        {
            "id": "win",
            "type": "condition",
            "kind": "dm_window_open",
            "config": {},
        },
        {
            "id": "dm",
            "type": "action",
            "kind": "private_reply",
            "config": {"body": "Sent you the price list in a message."},
        },
        {
            "id": "assign",
            "type": "action",
            "kind": "assign_human",
            "config": {},
        },
        {"id": "end", "type": "flow", "kind": "end"},
    ],
    "edges": [
        {"from": "t", "to": "kw"},
        {"from": "kw", "to": "win", "label": "yes"},
        {"from": "kw", "to": "end", "label": "no"},
        {"from": "win", "to": "dm", "label": "yes"},
        {"from": "win", "to": "assign", "label": "no"},
        {"from": "dm", "to": "end"},
        {"from": "assign", "to": "end"},
    ],
}


async def _make_conversation(
    session: AsyncSession,
    client: AsyncClient,
    *,
    platform: Platform,
    body: str,
    window_hours: float | None,
) -> Conversation:
    account = (await client.post(f"/api/v1/accounts/mock/{platform.value}")).json()
    now = datetime.now(UTC)
    conversation = Conversation(
        workspace_id=uuid.UUID(account["id"]) if False else None,
        social_account_id=uuid.UUID(account["id"]),
        platform=platform,
        kind=ConversationKind.COMMENT,
        external_thread_id=f"thread_{uuid.uuid4().hex[:12]}",
        participant_external_id=f"user_{uuid.uuid4().hex[:8]}",
        participant_handle="curious_customer",
        participant_name="Curious Customer",
        window_expires_at=(now + timedelta(hours=window_hours)) if window_hours else None,
        last_inbound_at=now - timedelta(minutes=5),
        last_message_at=now - timedelta(minutes=5),
    )

    from app.models.connections import SocialAccount

    stored = await session.get(SocialAccount, uuid.UUID(account["id"]))
    conversation.workspace_id = stored.workspace_id
    session.add(conversation)
    await session.flush()

    session.add(
        Message(
            conversation_id=conversation.id,
            workspace_id=conversation.workspace_id,
            external_id=f"msg_{uuid.uuid4().hex[:10]}",
            direction=MessageDirection.INBOUND,
            sent_by=SentBy.CONTACT,
            body=body,
            sent_at=now - timedelta(minutes=5),
        )
    )
    await session.flush()
    return conversation


async def test_node_catalog_reports_platform_capability(
    client: AsyncClient, owner: dict
) -> None:
    catalog = (await client.get("/api/v1/automations/node-catalog")).json()
    assert "private_reply" in catalog["actions"]
    assert "dm_window_open" in catalog["conditions"]

    capabilities = catalog["platform_capabilities"]
    assert capabilities["threads"]["dm"] is False
    assert capabilities["linkedin"]["dm"] is False
    assert capabilities["instagram"]["dm_window_hours"] == 24
    assert capabilities["instagram"]["human_only_outside_window"] is True


async def test_creating_a_dm_flow_for_threads_is_rejected(
    client: AsyncClient, owner: dict
) -> None:
    response = await client.post(
        "/api/v1/automations",
        json={
            "name": "Threads DM",
            "trigger": "comment_created",
            "platforms": ["threads"],
            "graph": {
                "nodes": [
                    {"id": "t", "type": "trigger", "kind": "comment_created"},
                    {"id": "d", "type": "action", "kind": "send_dm", "config": {"body": "hi"}},
                ],
                "edges": [{"from": "t", "to": "d"}],
            },
        },
    )
    assert response.status_code == 422
    problems = response.json()["error"]["details"]["problems"]
    assert any("direct message" in p for p in problems)


async def test_invalid_graph_is_rejected(client: AsyncClient, owner: dict) -> None:
    response = await client.post(
        "/api/v1/automations",
        json={
            "name": "Broken",
            "trigger": "comment_created",
            "platforms": ["instagram"],
            "graph": {
                "nodes": [
                    {"id": "t", "type": "trigger", "kind": "comment_created"},
                    {"id": "orphan", "type": "flow", "kind": "end"},
                ],
                "edges": [],
            },
        },
    )
    assert response.status_code == 422
    assert any(
        "unreachable" in p for p in response.json()["error"]["details"]["problems"]
    )


async def test_dry_run_reports_what_it_would_do(
    client: AsyncClient, owner: dict, session: AsyncSession
) -> None:
    conversation = await _make_conversation(
        session, client, platform=Platform.INSTAGRAM, body="what is the price?", window_hours=6
    )

    automation = (
        await client.post(
            "/api/v1/automations",
            json={
                "name": "Price to DM",
                "trigger": "comment_created",
                "platforms": ["instagram"],
                "graph": PRICE_FLOW,
                "is_enabled": True,
                "dry_run": True,
            },
        )
    ).json()

    run = (
        await client.post(
            f"/api/v1/automations/{automation['id']}/test",
            json={"body": "what is the price?", "conversation_id": str(conversation.id)},
        )
    ).json()

    assert run["status"] == "completed"
    assert run["was_dry_run"] is True

    outcomes = {step["node_id"]: step for step in run["trace"]}
    assert outcomes["kw"]["outcome"] == "yes"
    assert outcomes["win"]["outcome"] == "yes"
    assert outcomes["dm"]["detail"]["would_send"].startswith("Sent you the price list")


async def test_closed_window_converts_automated_send_to_a_human_draft(
    client: AsyncClient, owner: dict, session: AsyncSession
) -> None:
    conversation = await _make_conversation(
        session, client, platform=Platform.INSTAGRAM, body="how much?", window_hours=None
    )
    conversation.window_expires_at = datetime.now(UTC) - timedelta(hours=2)
    await session.flush()

    automation = (
        await client.post(
            "/api/v1/automations",
            json={
                "name": "Window compliance",
                "trigger": "comment_created",
                "platforms": ["instagram"],
                "graph": {
                    "nodes": [
                        {"id": "t", "type": "trigger", "kind": "comment_created"},
                        {
                            "id": "dm",
                            "type": "action",
                            "kind": "send_dm",
                            "config": {"body": "Here is the price list"},
                        },
                        {"id": "end", "type": "flow", "kind": "end"},
                    ],
                    "edges": [{"from": "t", "to": "dm"}, {"from": "dm", "to": "end"}],
                },
                "is_enabled": True,
                "dry_run": False,
            },
        )
    ).json()

    run = (
        await client.post(
            f"/api/v1/automations/{automation['id']}/test",
            json={"body": "how much?", "conversation_id": str(conversation.id)},
        )
    ).json()

    step = next(s for s in run["trace"] if s["node_id"] == "dm")
    assert step["detail"]["converted_to_draft"] is True
    assert step["detail"]["compliance"] == "human_required_outside_window"
    assert "human" in step["detail"]["reason"].lower()


async def test_halted_automation_skips(client: AsyncClient, owner: dict) -> None:
    automation = (
        await client.post(
            "/api/v1/automations",
            json={
                "name": "Halt me",
                "trigger": "comment_created",
                "platforms": ["instagram"],
                "graph": PRICE_FLOW,
                "is_enabled": True,
            },
        )
    ).json()

    halted = (await client.post(f"/api/v1/automations/{automation['id']}/halt")).json()
    assert halted["is_enabled"] is False
    assert halted["halted_at"]

    run = (
        await client.post(
            f"/api/v1/automations/{automation['id']}/test", json={"body": "price?"}
        )
    ).json()
    assert run["status"] == "skipped"
    assert run["halt_reason"] == "Stopped by an administrator"
    assert run["trace"] == []

    resumed = (await client.post(f"/api/v1/automations/{automation['id']}/resume")).json()
    assert resumed["halted_at"] is None


async def test_runs_are_traced(client: AsyncClient, owner: dict) -> None:
    automation = (
        await client.post(
            "/api/v1/automations",
            json={
                "name": "Traced",
                "trigger": "comment_created",
                "platforms": ["instagram"],
                "graph": PRICE_FLOW,
            },
        )
    ).json()

    await client.post(
        f"/api/v1/automations/{automation['id']}/test", json={"body": "no keywords here"}
    )

    runs = (await client.get(f"/api/v1/automations/{automation['id']}/runs")).json()
    assert runs["items"]
    trace = runs["items"][0]["trace"]
    assert trace[0]["node_type"] == "trigger"
    assert any(step["node_id"] == "kw" and step["outcome"] == "no" for step in trace)


async def test_ai_status_reports_disabled_without_a_key(
    client: AsyncClient, owner: dict
) -> None:
    status = (await client.get("/api/v1/ai/status")).json()
    assert status["enabled"] is False
    assert status["provider"] == "none"
    assert status["remaining_tokens"] == status["budget_tokens"]


async def test_ai_endpoints_fail_cleanly_without_a_key(
    client: AsyncClient, owner: dict
) -> None:
    response = await client.post(
        "/api/v1/ai/caption",
        json={"brief": "New single origin launch", "platforms": ["instagram", "x"]},
    )
    assert response.status_code == 501
    assert response.json()["error"]["code"] == "not_configured"
    assert "GEMINI_API_KEY" in response.json()["error"]["message"]


async def test_ai_draft_degrades_to_empty_string(
    client: AsyncClient, owner: dict, session: AsyncSession
) -> None:
    conversation = await _make_conversation(
        session, client, platform=Platform.FACEBOOK, body="do you ship?", window_hours=12
    )
    response = await client.post(f"/api/v1/inbox/{conversation.id}/ai-draft")
    assert response.status_code == 200
    assert response.json() == {"draft": "", "enabled": False}


async def test_heuristic_classifier_runs_without_ai(client: AsyncClient, owner: dict) -> None:
    from app.services.ai import classify_message

    result = await classify_message(None, body="how much does shipping cost?")
    assert result["intent"] in {"question_price", "question_shipping"}
    assert result["confidence"] > 0
