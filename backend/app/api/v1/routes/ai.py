from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.deps import DbSession, Workspace_
from app.core.rbac import Permission
from app.models.enums import Platform
from app.services import ai as ai_service

router = APIRouter(prefix="/ai", tags=["ai"])


class CaptionRequest(BaseModel):
    brief: str = Field(min_length=3, max_length=4000)
    platforms: list[Platform] = Field(min_length=1)
    tone: str = Field(default="professional", max_length=40)


class RewriteRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    instruction: str = Field(min_length=1, max_length=200)
    platform: Platform | None = None


class HashtagRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    platform: Platform


class AltTextRequest(BaseModel):
    description: str = Field(min_length=1, max_length=2000)


class ClassifyRequest(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


@router.get("/status")
async def status(session: DbSession, context: Workspace_) -> dict[str, Any]:
    context.require(Permission.ANALYTICS_READ)
    return await ai_service.usage_summary(session, workspace_id=context.workspace_id)


@router.post("/caption")
async def caption(
    payload: CaptionRequest, session: DbSession, context: Workspace_
) -> dict[str, Any]:
    context.require(Permission.AI_USE)
    result = await ai_service.generate_caption(
        session,
        workspace_id=context.workspace_id,
        user_id=context.user.id,
        brief=payload.brief,
        platforms=payload.platforms,
        brand_voice=context.workspace.brand_voice,
        tone=payload.tone,
    )
    await session.commit()
    return {"captions": result}


@router.post("/rewrite")
async def rewrite(
    payload: RewriteRequest, session: DbSession, context: Workspace_
) -> dict[str, str]:
    context.require(Permission.AI_USE)
    text = await ai_service.rewrite(
        session,
        workspace_id=context.workspace_id,
        user_id=context.user.id,
        text=payload.text,
        instruction=payload.instruction,
        platform=payload.platform,
        brand_voice=context.workspace.brand_voice,
    )
    await session.commit()
    return {"text": text}


@router.post("/hashtags")
async def hashtags(
    payload: HashtagRequest, session: DbSession, context: Workspace_
) -> dict[str, list[str]]:
    context.require(Permission.AI_USE)
    tags = await ai_service.generate_hashtags(
        session,
        workspace_id=context.workspace_id,
        user_id=context.user.id,
        text=payload.text,
        platform=payload.platform,
    )
    await session.commit()
    return {"hashtags": tags}


@router.post("/alt-text")
async def alt_text(
    payload: AltTextRequest, session: DbSession, context: Workspace_
) -> dict[str, str]:
    context.require(Permission.AI_USE)
    text = await ai_service.generate_alt_text(
        session,
        workspace_id=context.workspace_id,
        user_id=context.user.id,
        description=payload.description,
    )
    await session.commit()
    return {"alt_text": text}


@router.post("/classify")
async def classify(
    payload: ClassifyRequest, session: DbSession, context: Workspace_
) -> dict[str, Any]:
    context.require(Permission.AI_USE)
    result = await ai_service.classify_message(
        session,
        body=payload.body,
        context={"workspace_id": context.workspace_id},
    )
    await session.commit()
    return result
