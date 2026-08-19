from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ValidationError
from app.core.log import get_logger
from app.models.automation import Automation, AutomationCooldown, AutomationRun
from app.models.conversations import Conversation
from app.models.enums import (
    AutomationRunStatus,
    ConversationStatus,
    NotificationKind,
    Platform,
    SentBy,
)
from app.models.operations import Notification
from app.platforms.capabilities import manifest_for
from app.services import inbox as inbox_service

logger = get_logger("automation")

MAX_NODE_VISITS = 60

TRIGGER_TYPES = {
    "comment_created",
    "dm_received",
    "mention_created",
    "story_reply",
    "follower_gained",
    "post_published",
    "post_failed",
    "schedule",
    "webhook",
    "sheet_row_added",
    "manual",
}

CONDITION_TYPES = {
    "keyword",
    "regex",
    "ai_intent",
    "sentiment",
    "business_hours",
    "dm_window_open",
    "first_time_contact",
    "platform_is",
    "already_messaged_today",
    "follower_count",
}

ACTION_TYPES = {
    "reply_comment",
    "private_reply",
    "send_dm",
    "like_comment",
    "hide_comment",
    "delete_comment",
    "assign_human",
    "add_tag",
    "close_conversation",
    "notify",
    "wait",
    "ai_reply",
    "webhook",
}

FLOW_TYPES = {"branch", "split", "end"}

SEND_ACTIONS = {"reply_comment", "private_reply", "send_dm", "ai_reply"}

MODE_FOR_ACTION = {
    "reply_comment": "reply",
    "private_reply": "private_reply",
    "send_dm": "dm",
    "ai_reply": "reply",
}


@dataclass(slots=True)
class NodeResult:
    node_id: str
    node_type: str
    outcome: str
    detail: dict[str, Any] = field(default_factory=dict)
    duration_ms: int = 0


@dataclass(slots=True)
class RunOutcome:
    status: AutomationRunStatus
    trace: list[dict[str, Any]]
    halt_reason: str | None = None
    actions_taken: int = 0
    drafts_created: int = 0


class Graph:
    __slots__ = ("nodes", "edges", "_by_id", "_out")

    def __init__(self, payload: dict[str, Any]) -> None:
        self.nodes = payload.get("nodes") or []
        self.edges = payload.get("edges") or []
        self._by_id = {node["id"]: node for node in self.nodes}
        self._out: dict[str, list[dict[str, Any]]] = {}
        for edge in self.edges:
            self._out.setdefault(edge["from"], []).append(edge)

    def node(self, node_id: str) -> dict[str, Any] | None:
        return self._by_id.get(node_id)

    def entry(self) -> dict[str, Any] | None:
        return next((node for node in self.nodes if node.get("type") == "trigger"), None)

    def next_id(self, node_id: str, label: str = "next") -> str | None:
        edges = self._out.get(node_id, [])
        exact = next((e for e in edges if e.get("label", "next") == label), None)
        if exact is not None:
            return exact["to"]
        if label == "next" and edges:
            return edges[0]["to"]
        return None


def validate_graph(payload: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    nodes = payload.get("nodes") or []
    edges = payload.get("edges") or []

    if not nodes:
        return ["The flow has no nodes"]

    ids = [node.get("id") for node in nodes]
    if len(set(ids)) != len(ids):
        problems.append("Two nodes share the same id")

    triggers = [node for node in nodes if node.get("type") == "trigger"]
    if len(triggers) != 1:
        problems.append("A flow needs exactly one trigger node")

    known = TRIGGER_TYPES | CONDITION_TYPES | ACTION_TYPES | FLOW_TYPES | {"trigger"}
    for node in nodes:
        kind = node.get("kind") or node.get("type")
        if kind not in known:
            problems.append(f"Unknown node kind: {kind}")

    id_set = set(ids)
    for edge in edges:
        if edge.get("from") not in id_set or edge.get("to") not in id_set:
            problems.append(f"Edge references a missing node: {edge}")

    reachable: set[str] = set()
    if triggers:
        graph = Graph(payload)
        stack = [triggers[0]["id"]]
        while stack:
            current = stack.pop()
            if current in reachable:
                continue
            reachable.add(current)
            for edge in graph._out.get(current, []):
                stack.append(edge["to"])
    orphans = id_set - reachable
    if orphans:
        problems.append(f"These nodes are unreachable from the trigger: {sorted(orphans)}")

    return problems


def assert_platform_supports(automation: Automation, payload: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    graph = Graph(payload)
    platforms = [Platform(p) for p in (automation.platforms or [])]
    if not platforms:
        return problems

    for node in graph.nodes:
        kind = node.get("kind") or node.get("type")
        for platform in platforms:
            capability = manifest_for(platform).conversations
            if kind == "send_dm" and not capability.dm:
                problems.append(
                    f"{manifest_for(platform).label} has no direct message API, "
                    f"so the send DM node cannot run for it"
                )
            if kind == "private_reply" and not capability.private_reply:
                problems.append(
                    f"{manifest_for(platform).label} does not support private replies"
                )
            if kind == "hide_comment" and not capability.can_hide_comments:
                problems.append(
                    f"{manifest_for(platform).label} cannot hide comments through the API"
                )
    return sorted(set(problems))


def _within_business_hours(config: dict[str, Any], timezone_name: str) -> bool:
    hours = config.get("hours") or {}
    if not hours:
        return True
    now = datetime.now(ZoneInfo(config.get("timezone") or timezone_name))
    window = hours.get(str(now.weekday()))
    if not window:
        return False
    start, end = window
    minutes = now.hour * 60 + now.minute
    return int(start) <= minutes <= int(end)


def _match_keyword(body: str, config: dict[str, Any]) -> bool:
    words = [w.strip().lower() for w in (config.get("keywords") or []) if w.strip()]
    if not words:
        return False
    haystack = body.lower()
    if config.get("match") == "all":
        return all(word in haystack for word in words)
    if config.get("whole_word"):
        return any(
            re.search(rf"\b{re.escape(word)}\b", haystack) is not None for word in words
        )
    return any(word in haystack for word in words)


async def _evaluate_condition(
    session: AsyncSession,
    node: dict[str, Any],
    context: dict[str, Any],
) -> tuple[bool, dict[str, Any]]:
    kind = node.get("kind") or node.get("type")
    config = node.get("config") or {}
    body = context.get("body", "") or ""
    conversation: Conversation | None = context.get("conversation")

    if kind == "keyword":
        matched = _match_keyword(body, config)
        return matched, {"matched": matched, "keywords": config.get("keywords")}

    if kind == "regex":
        pattern = config.get("pattern") or ""
        try:
            matched = re.search(pattern, body, re.IGNORECASE) is not None
        except re.error as exc:
            return False, {"error": f"invalid regex: {exc}"}
        return matched, {"matched": matched, "pattern": pattern}

    if kind == "sentiment":
        wanted = set(config.get("values") or ["negative"])
        actual = (conversation.sentiment.value if conversation else "unknown")
        return actual in wanted, {"sentiment": actual, "wanted": sorted(wanted)}

    if kind == "ai_intent":
        from app.services import ai as ai_service

        wanted = set(config.get("values") or [])
        classification = await ai_service.classify_message(session, body=body, context=context)
        intent = classification.get("intent", "unknown")
        if conversation is not None and intent != "unknown":
            conversation.intent = intent
        return intent in wanted, {"intent": intent, "wanted": sorted(wanted)}

    if kind == "business_hours":
        inside = _within_business_hours(config, context.get("timezone", "UTC"))
        return inside, {"inside_business_hours": inside}

    if kind == "dm_window_open":
        if conversation is None:
            return False, {"reason": "no conversation"}
        is_open = inbox_service.window_is_open(conversation)
        return is_open, {
            "window_open": is_open,
            "remaining_seconds": inbox_service.window_remaining_seconds(conversation),
        }

    if kind == "first_time_contact":
        if conversation is None:
            return False, {"reason": "no conversation"}
        seen = await session.scalar(
            select(AutomationRun.id).where(
                AutomationRun.contact_external_id == conversation.participant_external_id,
                AutomationRun.id != context.get("run_id"),
            )
        )
        return seen is None, {"first_time": seen is None}

    if kind == "platform_is":
        wanted = set(config.get("values") or [])
        actual = context.get("platform", "")
        return actual in wanted, {"platform": actual, "wanted": sorted(wanted)}

    if kind == "already_messaged_today":
        if conversation is None:
            return False, {"reason": "no conversation"}
        count = conversation.automated_message_count
        limit = int(config.get("limit", 1))
        return count >= limit, {"automated_today": count, "limit": limit}

    if kind == "follower_count":
        threshold = int(config.get("min", 0))
        actual = int(context.get("follower_count", 0))
        return actual >= threshold, {"followers": actual, "min": threshold}

    return False, {"error": f"unknown condition: {kind}"}


async def _check_cooldown(
    session: AsyncSession, automation: Automation, contact_id: str | None
) -> str | None:
    if contact_id is None:
        return None

    today = datetime.now(UTC).strftime("%Y-%m-%d")
    record = await session.scalar(
        select(AutomationCooldown).where(
            AutomationCooldown.automation_id == automation.id,
            AutomationCooldown.contact_external_id == contact_id,
        )
    )
    if record is None:
        return None

    if record.day == today and record.runs_today >= automation.max_runs_per_contact_per_day:
        return (
            f"This contact already hit the daily cap of "
            f"{automation.max_runs_per_contact_per_day} automated messages"
        )

    elapsed = (datetime.now(UTC) - record.last_run_at).total_seconds()
    if elapsed < automation.cooldown_seconds:
        return (
            f"Cooldown active, {int(automation.cooldown_seconds - elapsed)}s remaining "
            f"for this contact"
        )
    return None


async def _touch_cooldown(
    session: AsyncSession, automation: Automation, platform: Platform, contact_id: str | None
) -> None:
    if contact_id is None:
        return
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    record = await session.scalar(
        select(AutomationCooldown).where(
            AutomationCooldown.automation_id == automation.id,
            AutomationCooldown.contact_external_id == contact_id,
        )
    )
    if record is None:
        session.add(
            AutomationCooldown(
                automation_id=automation.id,
                platform=platform,
                contact_external_id=contact_id,
                last_run_at=datetime.now(UTC),
                runs_today=1,
                day=today,
            )
        )
        return
    record.runs_today = record.runs_today + 1 if record.day == today else 1
    record.day = today
    record.last_run_at = datetime.now(UTC)


async def _run_action(
    session: AsyncSession,
    automation: Automation,
    node: dict[str, Any],
    context: dict[str, Any],
    outcome: RunOutcome,
) -> tuple[str, dict[str, Any]]:
    kind = node.get("kind") or node.get("type")
    config = node.get("config") or {}
    conversation: Conversation | None = context.get("conversation")
    dry_run = context["dry_run"]

    if kind == "wait":
        return "next", {"waited_seconds": int(config.get("seconds", 0)), "simulated": True}

    if kind == "notify":
        if not dry_run:
            session.add(
                Notification(
                    workspace_id=automation.workspace_id,
                    kind=NotificationKind.MENTION_RECEIVED,
                    title=config.get("title") or f"Automation: {automation.name}",
                    body=(config.get("body") or context.get("body", ""))[:1000],
                    severity=config.get("severity", "info"),
                    link=(
                        f"/inbox/{conversation.id}" if conversation is not None else "/automations"
                    ),
                )
            )
        outcome.actions_taken += 1
        return "next", {"notified": True}

    if conversation is None:
        return "next", {"skipped": "this action needs a conversation"}

    if kind == "assign_human":
        if not dry_run:
            conversation.assigned_to_id = (
                uuid.UUID(config["user_id"]) if config.get("user_id") else None
            )
        outcome.actions_taken += 1
        return "next", {"assigned_to": config.get("user_id")}

    if kind == "add_tag":
        tag = config.get("tag")
        if tag and not dry_run:
            conversation.tags = sorted({*(conversation.tags or []), tag})
        outcome.actions_taken += 1
        return "next", {"tag": tag}

    if kind == "close_conversation":
        if not dry_run:
            conversation.status = ConversationStatus.CLOSED
        outcome.actions_taken += 1
        return "next", {"closed": True}

    if kind in {"like_comment", "hide_comment", "delete_comment"}:
        action = kind.replace("_comment", "")
        if dry_run:
            outcome.actions_taken += 1
            return "next", {"would_moderate": action}
        try:
            await inbox_service.moderate(session, conversation=conversation, action=action)
        except ValidationError as exc:
            return "next", {"moderation_skipped": exc.message}
        outcome.actions_taken += 1
        return "next", {"moderated": action}

    if kind in SEND_ACTIONS:
        body = config.get("body") or ""
        if kind == "ai_reply":
            from app.services import ai as ai_service

            body = await ai_service.draft_reply(
                session,
                workspace_id=automation.workspace_id,
                incoming=context.get("body", ""),
                tone=config.get("tone", "helpful"),
                brand_voice=context.get("brand_voice"),
            )
        if not body.strip():
            return "next", {"skipped": "empty message body"}

        mode = MODE_FOR_ACTION[kind]

        try:
            await inbox_service.assert_can_send(
                session, conversation, mode=mode, automated=True
            )
        except inbox_service.WindowClosedError as exc:
            if not dry_run:
                await inbox_service.save_draft(
                    session,
                    conversation=conversation,
                    body=body,
                    reason=exc.message,
                    automation_run_id=context.get("run_id"),
                )
                conversation.assigned_to_id = conversation.assigned_to_id or None
            outcome.drafts_created += 1
            return "next", {
                "converted_to_draft": True,
                "reason": exc.message,
                "compliance": "human_required_outside_window",
            }
        except Exception as exc:
            return "next", {"send_blocked": str(exc)}

        if dry_run:
            outcome.actions_taken += 1
            return "next", {"would_send": body[:200], "mode": mode}

        message = await inbox_service.send_reply(
            session,
            conversation=conversation,
            body=body,
            mode=mode,
            sent_by=SentBy.AI if kind == "ai_reply" else SentBy.AUTOMATION,
            automation_run_id=context.get("run_id"),
        )
        outcome.actions_taken += 1
        return "next", {"sent": True, "mode": mode, "message_id": str(message.id)}

    if kind == "webhook":
        import httpx

        url = config.get("url")
        if not url or dry_run:
            return "next", {"would_call": url}
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.post(url, json=context.get("payload") or {})
            outcome.actions_taken += 1
            return "next", {"status": response.status_code}
        except Exception as exc:
            return "next", {"webhook_error": str(exc)}

    return "next", {"skipped": f"unknown action {kind}"}


async def execute(
    session: AsyncSession,
    *,
    automation: Automation,
    trigger_payload: dict[str, Any],
    conversation: Conversation | None = None,
    dry_run: bool | None = None,
    timezone_name: str = "UTC",
    brand_voice: str | None = None,
) -> AutomationRun:
    started = datetime.now(UTC)
    clock = time.perf_counter()
    is_dry = automation.dry_run if dry_run is None else dry_run

    run = AutomationRun(
        automation_id=automation.id,
        workspace_id=automation.workspace_id,
        automation_version=automation.version,
        conversation_id=conversation.id if conversation else None,
        contact_external_id=(
            conversation.participant_external_id if conversation else None
        ),
        status=AutomationRunStatus.RUNNING,
        was_dry_run=is_dry,
        trigger_payload=trigger_payload,
        node_trace=[],
        started_at=started,
    )
    session.add(run)
    await session.flush()

    outcome = RunOutcome(status=AutomationRunStatus.COMPLETED, trace=[])

    if automation.halted_at is not None:
        outcome.status = AutomationRunStatus.SKIPPED
        outcome.halt_reason = automation.halted_reason or "Automation is halted"
    elif not automation.is_enabled and not is_dry:
        outcome.status = AutomationRunStatus.SKIPPED
        outcome.halt_reason = "Automation is disabled"
    else:
        contact_id = conversation.participant_external_id if conversation else None
        cooldown = await _check_cooldown(session, automation, contact_id)
        if cooldown and not is_dry:
            outcome.status = AutomationRunStatus.SKIPPED
            outcome.halt_reason = cooldown
        else:
            context: dict[str, Any] = {
                "run_id": run.id,
                "conversation": conversation,
                "body": trigger_payload.get("body", ""),
                "platform": trigger_payload.get("platform", ""),
                "follower_count": trigger_payload.get("follower_count", 0),
                "payload": trigger_payload,
                "dry_run": is_dry,
                "timezone": timezone_name,
                "brand_voice": brand_voice,
            }
            await _walk(session, automation, context, outcome)

            if outcome.actions_taken and not is_dry:
                await _touch_cooldown(
                    session,
                    automation,
                    conversation.platform if conversation else Platform.FACEBOOK,
                    contact_id,
                )

    run.status = outcome.status
    run.node_trace = outcome.trace
    run.halt_reason = outcome.halt_reason
    run.finished_at = datetime.now(UTC)
    run.duration_ms = int((time.perf_counter() - clock) * 1000)

    if outcome.status is AutomationRunStatus.COMPLETED and not is_dry:
        automation.last_run_at = datetime.now(UTC)
        automation.run_count += 1

    logger.info(
        "automation_run",
        automation=automation.name,
        status=outcome.status.value,
        dry_run=is_dry,
        actions=outcome.actions_taken,
        drafts=outcome.drafts_created,
        nodes=len(outcome.trace),
    )
    return run


async def _walk(
    session: AsyncSession,
    automation: Automation,
    context: dict[str, Any],
    outcome: RunOutcome,
) -> None:
    graph = Graph(automation.graph or {})
    entry = graph.entry()
    if entry is None:
        outcome.status = AutomationRunStatus.FAILED
        outcome.halt_reason = "The flow has no trigger node"
        return

    current_id: str | None = graph.next_id(entry["id"])
    outcome.trace.append(
        {
            "node_id": entry["id"],
            "node_type": "trigger",
            "outcome": "fired",
            "detail": {"trigger": automation.trigger.value},
        }
    )

    visits = 0
    while current_id is not None:
        visits += 1
        if visits > MAX_NODE_VISITS:
            outcome.status = AutomationRunStatus.HALTED
            outcome.halt_reason = f"Flow exceeded {MAX_NODE_VISITS} node visits, stopping"
            return

        node = graph.node(current_id)
        if node is None:
            outcome.status = AutomationRunStatus.FAILED
            outcome.halt_reason = f"Edge points at a missing node: {current_id}"
            return

        kind = node.get("kind") or node.get("type")
        step_clock = time.perf_counter()

        if kind == "end":
            outcome.trace.append(
                {"node_id": node["id"], "node_type": "end", "outcome": "stop", "detail": {}}
            )
            return

        if kind in CONDITION_TYPES:
            passed, detail = await _evaluate_condition(session, node, context)
            label = "yes" if passed else "no"
            outcome.trace.append(
                {
                    "node_id": node["id"],
                    "node_type": kind,
                    "outcome": label,
                    "detail": detail,
                    "duration_ms": int((time.perf_counter() - step_clock) * 1000),
                }
            )
            current_id = graph.next_id(node["id"], label)
            continue

        if kind == "split":
            config = node.get("config") or {}
            weight = float(config.get("weight_a", 0.5))
            seed = str(context.get("run_id"))
            label = "a" if (hash(seed) % 1000) / 1000 < weight else "b"
            outcome.trace.append(
                {
                    "node_id": node["id"],
                    "node_type": "split",
                    "outcome": label,
                    "detail": {"weight_a": weight},
                }
            )
            current_id = graph.next_id(node["id"], label)
            continue

        label, detail = await _run_action(session, automation, node, context, outcome)
        outcome.trace.append(
            {
                "node_id": node["id"],
                "node_type": kind,
                "outcome": label,
                "detail": detail,
                "duration_ms": int((time.perf_counter() - step_clock) * 1000),
            }
        )
        current_id = graph.next_id(node["id"], label)


def _self_check() -> None:
    good = {
        "nodes": [
            {"id": "t", "type": "trigger", "kind": "comment_created"},
            {"id": "c", "type": "condition", "kind": "keyword", "config": {"keywords": ["price"]}},
            {"id": "a", "type": "action", "kind": "private_reply", "config": {"body": "hi"}},
            {"id": "e", "type": "flow", "kind": "end"},
        ],
        "edges": [
            {"from": "t", "to": "c"},
            {"from": "c", "to": "a", "label": "yes"},
            {"from": "c", "to": "e", "label": "no"},
        ],
    }
    assert validate_graph(good) == []

    assert validate_graph({"nodes": [], "edges": []}) == ["The flow has no nodes"]

    no_trigger = {"nodes": [{"id": "a", "type": "action", "kind": "notify"}], "edges": []}
    assert any("exactly one trigger" in p for p in validate_graph(no_trigger))

    two_triggers = {
        "nodes": [
            {"id": "t1", "type": "trigger", "kind": "comment_created"},
            {"id": "t2", "type": "trigger", "kind": "dm_received"},
        ],
        "edges": [],
    }
    assert any("exactly one trigger" in p for p in validate_graph(two_triggers))

    orphan = {
        "nodes": [
            {"id": "t", "type": "trigger", "kind": "comment_created"},
            {"id": "x", "type": "flow", "kind": "end"},
        ],
        "edges": [],
    }
    assert any("unreachable" in p for p in validate_graph(orphan))

    dangling = {
        "nodes": [{"id": "t", "type": "trigger", "kind": "comment_created"}],
        "edges": [{"from": "t", "to": "nope"}],
    }
    assert any("missing node" in p for p in validate_graph(dangling))

    graph = Graph(good)
    assert graph.entry()["id"] == "t"
    assert graph.next_id("t") == "c"
    assert graph.next_id("c", "yes") == "a"
    assert graph.next_id("c", "no") == "e"
    assert graph.next_id("a") is None

    assert _match_keyword("What is the PRICE?", {"keywords": ["price"]}) is True
    assert _match_keyword("nothing here", {"keywords": ["price"]}) is False
    assert _match_keyword("price and stock", {"keywords": ["price", "stock"], "match": "all"}) is True
    assert _match_keyword("price only", {"keywords": ["price", "stock"], "match": "all"}) is False
    assert _match_keyword("pricing", {"keywords": ["price"], "whole_word": True}) is False
    assert _match_keyword("the price is", {"keywords": ["price"], "whole_word": True}) is True

    all_day = {"hours": {str(d): [0, 1439] for d in range(7)}}
    assert _within_business_hours(all_day, "UTC") is True
    assert _within_business_hours({"hours": {}}, "UTC") is True
    assert _within_business_hours({"hours": {"9": [540, 1020]}}, "UTC") is False

    class FakeAutomation:
        platforms = ["threads", "instagram"]

    problems = assert_platform_supports(
        FakeAutomation(),
        {
            "nodes": [
                {"id": "t", "type": "trigger", "kind": "comment_created"},
                {"id": "d", "type": "action", "kind": "send_dm"},
            ],
            "edges": [{"from": "t", "to": "d"}],
        },
    )
    assert any("Threads" in p and "direct message" in p for p in problems), problems
    assert not any("Instagram" in p and "direct message" in p for p in problems)

    print("automation self-check passed")


if __name__ == "__main__":
    _self_check()
