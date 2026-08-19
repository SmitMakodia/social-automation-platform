from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import DbSession, Workspace_
from app.core.errors import NotFoundError, ValidationError
from app.core.rbac import Permission
from app.db.pagination import apply_keyset, build_page, clamp_limit
from app.models.automation import Automation, AutomationRun
from app.models.enums import AutomationTrigger, Platform
from app.platforms.capabilities import manifest_for
from app.schemas.common import OkResponse, PageResponse
from app.services import automation as automation_service
from app.services import inbox as inbox_service

router = APIRouter(prefix="/automations", tags=["automations"])


class AutomationRequest(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    trigger: AutomationTrigger
    platforms: list[Platform] = Field(default_factory=list)
    social_account_ids: list[uuid.UUID] = Field(default_factory=list)
    graph: dict = Field(default_factory=dict)
    is_enabled: bool = False
    dry_run: bool = True
    cooldown_seconds: int = Field(default=300, ge=0, le=86400)
    max_runs_per_contact_per_day: int = Field(default=3, ge=1, le=100)
    max_runs_per_day: int = Field(default=500, ge=1, le=100000)
    business_hours: dict = Field(default_factory=dict)


class TestRunRequest(BaseModel):
    body: str = Field(default="", max_length=4000)
    platform: Platform | None = None
    conversation_id: uuid.UUID | None = None


def _out(automation: Automation) -> dict[str, Any]:
    return {
        "id": str(automation.id),
        "name": automation.name,
        "description": automation.description,
        "trigger": automation.trigger.value,
        "platforms": list(automation.platforms or []),
        "social_account_ids": [str(a) for a in (automation.social_account_ids or [])],
        "graph": automation.graph or {},
        "is_enabled": automation.is_enabled,
        "dry_run": automation.dry_run,
        "version": automation.version,
        "cooldown_seconds": automation.cooldown_seconds,
        "max_runs_per_contact_per_day": automation.max_runs_per_contact_per_day,
        "max_runs_per_day": automation.max_runs_per_day,
        "business_hours": automation.business_hours or {},
        "halted_at": automation.halted_at.isoformat() if automation.halted_at else None,
        "halted_reason": automation.halted_reason,
        "last_run_at": automation.last_run_at.isoformat() if automation.last_run_at else None,
        "run_count": automation.run_count,
        "created_at": automation.created_at.isoformat(),
    }


async def _load(
    session: DbSession, workspace_id: uuid.UUID, automation_id: uuid.UUID
) -> Automation:
    automation = await session.scalar(
        select(Automation).where(
            Automation.id == automation_id, Automation.workspace_id == workspace_id
        )
    )
    if automation is None:
        raise NotFoundError("Automation not found")
    return automation


@router.get("/node-catalog")
async def node_catalog(context: Workspace_) -> dict[str, Any]:
    context.require(Permission.AUTOMATION_READ)
    return {
        "triggers": sorted(automation_service.TRIGGER_TYPES),
        "conditions": sorted(automation_service.CONDITION_TYPES),
        "actions": sorted(automation_service.ACTION_TYPES),
        "flow": sorted(automation_service.FLOW_TYPES),
        "platform_capabilities": {
            platform.value: {
                "label": manifest_for(platform).label,
                "color_slot": manifest_for(platform).color_slot,
                "comments": manifest_for(platform).conversations.comments,
                "dm": manifest_for(platform).conversations.dm,
                "private_reply": manifest_for(platform).conversations.private_reply,
                "dm_window_hours": manifest_for(platform).conversations.dm_window_hours,
                "can_hide_comments": manifest_for(platform).conversations.can_hide_comments,
                "can_delete_comments": manifest_for(platform).conversations.can_delete_comments,
                "can_like_comments": manifest_for(platform).conversations.can_like_comments,
                "human_only_outside_window": manifest_for(
                    platform
                ).conversations.human_only_outside_window,
            }
            for platform in Platform
        },
    }


@router.get("", response_model=list[dict])
async def list_automations(session: DbSession, context: Workspace_) -> list[dict[str, Any]]:
    context.require(Permission.AUTOMATION_READ)
    rows = (
        await session.scalars(
            select(Automation)
            .where(Automation.workspace_id == context.workspace_id)
            .order_by(Automation.created_at.desc())
        )
    ).all()
    return [_out(row) for row in rows]


@router.post("", response_model=dict, status_code=201)
async def create_automation(
    payload: AutomationRequest, session: DbSession, context: Workspace_
) -> dict[str, Any]:
    context.require(Permission.AUTOMATION_MANAGE)

    problems = automation_service.validate_graph(payload.graph)
    if problems:
        raise ValidationError("The flow has problems", details={"problems": problems})

    automation = Automation(
        workspace_id=context.workspace_id,
        name=payload.name,
        description=payload.description,
        trigger=payload.trigger,
        platforms=[p.value for p in payload.platforms],
        social_account_ids=payload.social_account_ids,
        graph=payload.graph,
        is_enabled=payload.is_enabled,
        dry_run=payload.dry_run,
        cooldown_seconds=payload.cooldown_seconds,
        max_runs_per_contact_per_day=payload.max_runs_per_contact_per_day,
        max_runs_per_day=payload.max_runs_per_day,
        business_hours=payload.business_hours,
        created_by_id=context.user.id,
    )

    capability_problems = automation_service.assert_platform_supports(automation, payload.graph)
    if capability_problems:
        raise ValidationError(
            "This flow uses actions the selected platforms do not support",
            details={"problems": capability_problems},
        )

    session.add(automation)
    await session.commit()
    return _out(automation)


@router.get("/{automation_id}", response_model=dict)
async def read_automation(
    automation_id: uuid.UUID, session: DbSession, context: Workspace_
) -> dict[str, Any]:
    context.require(Permission.AUTOMATION_READ)
    return _out(await _load(session, context.workspace_id, automation_id))


@router.patch("/{automation_id}", response_model=dict)
async def update_automation(
    automation_id: uuid.UUID,
    payload: AutomationRequest,
    session: DbSession,
    context: Workspace_,
) -> dict[str, Any]:
    context.require(Permission.AUTOMATION_MANAGE)
    automation = await _load(session, context.workspace_id, automation_id)

    problems = automation_service.validate_graph(payload.graph)
    if problems:
        raise ValidationError("The flow has problems", details={"problems": problems})

    automation.name = payload.name
    automation.description = payload.description
    automation.trigger = payload.trigger
    automation.platforms = [p.value for p in payload.platforms]
    automation.social_account_ids = payload.social_account_ids
    automation.graph = payload.graph
    automation.is_enabled = payload.is_enabled
    automation.dry_run = payload.dry_run
    automation.cooldown_seconds = payload.cooldown_seconds
    automation.max_runs_per_contact_per_day = payload.max_runs_per_contact_per_day
    automation.max_runs_per_day = payload.max_runs_per_day
    automation.business_hours = payload.business_hours
    automation.version += 1

    capability_problems = automation_service.assert_platform_supports(automation, payload.graph)
    if capability_problems:
        raise ValidationError(
            "This flow uses actions the selected platforms do not support",
            details={"problems": capability_problems},
        )

    await session.commit()
    return _out(automation)


@router.post("/{automation_id}/halt", response_model=dict)
async def halt(
    automation_id: uuid.UUID,
    session: DbSession,
    context: Workspace_,
    reason: str = Query(default="Stopped by an administrator"),
) -> dict[str, Any]:
    context.require(Permission.AUTOMATION_MANAGE)
    from datetime import UTC, datetime

    automation = await _load(session, context.workspace_id, automation_id)
    automation.halted_at = datetime.now(UTC)
    automation.halted_reason = reason
    automation.is_enabled = False
    await session.commit()
    return _out(automation)


@router.post("/{automation_id}/resume", response_model=dict)
async def resume(
    automation_id: uuid.UUID, session: DbSession, context: Workspace_
) -> dict[str, Any]:
    context.require(Permission.AUTOMATION_MANAGE)
    automation = await _load(session, context.workspace_id, automation_id)
    automation.halted_at = None
    automation.halted_reason = None
    await session.commit()
    return _out(automation)


@router.delete("/{automation_id}", response_model=OkResponse)
async def delete_automation(
    automation_id: uuid.UUID, session: DbSession, context: Workspace_
) -> OkResponse:
    context.require(Permission.AUTOMATION_MANAGE)
    automation = await _load(session, context.workspace_id, automation_id)
    await session.delete(automation)
    await session.commit()
    return OkResponse()


@router.post("/{automation_id}/test", response_model=dict)
async def test_run(
    automation_id: uuid.UUID,
    payload: TestRunRequest,
    session: DbSession,
    context: Workspace_,
) -> dict[str, Any]:
    context.require(Permission.AUTOMATION_MANAGE)
    automation = await _load(session, context.workspace_id, automation_id)

    conversation = None
    if payload.conversation_id is not None:
        conversation = await inbox_service.load_conversation(
            session,
            workspace_id=context.workspace_id,
            conversation_id=payload.conversation_id,
        )

    run = await automation_service.execute(
        session,
        automation=automation,
        trigger_payload={
            "body": payload.body,
            "platform": payload.platform.value if payload.platform else "",
            "workspace_id": str(context.workspace_id),
            "test": True,
        },
        conversation=conversation,
        dry_run=True,
        timezone_name=context.workspace.timezone,
        brand_voice=context.workspace.brand_voice,
    )
    await session.commit()

    return {
        "run_id": str(run.id),
        "status": run.status.value,
        "was_dry_run": run.was_dry_run,
        "halt_reason": run.halt_reason,
        "duration_ms": run.duration_ms,
        "trace": run.node_trace,
    }


@router.get("/{automation_id}/runs", response_model=PageResponse[dict])
async def list_runs(
    automation_id: uuid.UUID,
    session: DbSession,
    context: Workspace_,
    cursor: str | None = None,
    limit: int = 25,
) -> PageResponse[dict]:
    context.require(Permission.AUTOMATION_READ)
    await _load(session, context.workspace_id, automation_id)
    bounded = clamp_limit(limit)

    statement = apply_keyset(
        select(AutomationRun).where(AutomationRun.automation_id == automation_id),
        AutomationRun.created_at,
        AutomationRun.id,
        cursor,
        bounded,
    )
    rows = list((await session.scalars(statement)).all())
    page = build_page(rows, bounded)

    return PageResponse[dict](
        items=[
            {
                "id": str(row.id),
                "status": row.status.value,
                "was_dry_run": row.was_dry_run,
                "halt_reason": row.halt_reason,
                "contact_external_id": row.contact_external_id,
                "duration_ms": row.duration_ms,
                "trace": row.node_trace,
                "trigger_payload": row.trigger_payload,
                "started_at": row.started_at.isoformat(),
                "finished_at": row.finished_at.isoformat() if row.finished_at else None,
            }
            for row in page.items
        ],
        next_cursor=page.next_cursor,
        has_more=page.has_more,
    )
