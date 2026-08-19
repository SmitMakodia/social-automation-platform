from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, File, UploadFile
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import DbSession, Workspace_
from app.core.config import settings
from app.core.errors import NotFoundError, ValidationError
from app.core.rbac import Permission
from app.models.connections import GoogleConnection, SocialAccount
from app.models.enums import SheetSyncMode
from app.models.operations import SheetBinding
from app.schemas.common import OkResponse
from app.services import google as google_service

router = APIRouter(prefix="/google", tags=["google"])


class BindingRequest(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    spreadsheet_id: str = Field(min_length=10, max_length=120)
    sheet_name: str = Field(default="Sheet1", max_length=120)
    header_row: int = Field(default=1, ge=1, le=50)
    column_map: dict[str, int] = Field(default_factory=dict)
    mode: SheetSyncMode = SheetSyncMode.IMPORT_ONCE


class PreviewRequest(BaseModel):
    spreadsheet_id: str = Field(min_length=10, max_length=120)
    sheet_name: str = Field(default="Sheet1", max_length=120)
    header_row: int = Field(default=1, ge=1, le=50)


class DriveImportRequest(BaseModel):
    file_id: str = Field(min_length=5, max_length=200)
    folder_id: uuid.UUID | None = None


@router.get("/status")
async def status(session: DbSession, context: Workspace_) -> dict[str, Any]:
    context.require(Permission.SETTINGS_READ)
    connection = await session.scalar(
        select(GoogleConnection).where(GoogleConnection.workspace_id == context.workspace_id)
    )
    return {
        "configured": google_service.configured(),
        "connected": connection is not None,
        "email": connection.email if connection else None,
        "scopes": list(connection.granted_scopes) if connection else [],
        "redirect_uri": settings.redirect_uri(
            settings.platform_credentials("google").redirect_path
        ),
        "column_keys": list(google_service.COLUMN_KEYS),
    }


@router.post("/connect")
async def connect(context: Workspace_) -> dict[str, str]:
    context.require(Permission.SETTINGS_MANAGE)
    url = await google_service.begin_connect(context.workspace_id, context.user.id)
    return {"authorize_url": url}


@router.get("/drive")
async def browse_drive(
    session: DbSession,
    context: Workspace_,
    folder_id: str | None = None,
    query: str | None = None,
    page_token: str | None = None,
) -> dict[str, Any]:
    context.require(Permission.MEDIA_READ)
    return await google_service.list_drive_files(
        session,
        workspace_id=context.workspace_id,
        folder_id=folder_id,
        query=query,
        page_token=page_token,
    )


@router.post("/drive/import")
async def import_drive(
    payload: DriveImportRequest, session: DbSession, context: Workspace_
) -> dict[str, Any]:
    context.require(Permission.MEDIA_WRITE)
    asset = await google_service.import_drive_file(
        session,
        workspace_id=context.workspace_id,
        file_id=payload.file_id,
        user_id=context.user.id,
        folder_id=payload.folder_id,
    )
    await session.commit()
    return {
        "id": str(asset.id),
        "filename": asset.filename,
        "public_url": asset.public_url,
        "kind": asset.kind.value,
    }


@router.post("/sheets/preview")
async def preview_sheet(
    payload: PreviewRequest, session: DbSession, context: Workspace_
) -> dict[str, Any]:
    context.require(Permission.POST_WRITE)
    rows = await google_service.read_sheet(
        session,
        workspace_id=context.workspace_id,
        spreadsheet_id=payload.spreadsheet_id,
        sheet_name=payload.sheet_name,
        start_row=payload.header_row,
        end_row=payload.header_row + 20,
    )
    if not rows:
        raise ValidationError("That sheet range is empty")

    header = rows[0]
    mapping = google_service.infer_column_map(header)
    return {
        "header": header,
        "inferred_column_map": mapping,
        "sample_rows": rows[1:6],
        "unmapped": [key for key in google_service.COLUMN_KEYS if key not in mapping],
    }


@router.get("/sheets")
async def list_bindings(session: DbSession, context: Workspace_) -> list[dict[str, Any]]:
    context.require(Permission.POST_READ)
    rows = (
        await session.scalars(
            select(SheetBinding)
            .where(SheetBinding.workspace_id == context.workspace_id)
            .order_by(SheetBinding.created_at.desc())
        )
    ).all()
    return [
        {
            "id": str(row.id),
            "name": row.name,
            "spreadsheet_id": row.spreadsheet_id,
            "sheet_name": row.sheet_name,
            "mode": row.mode.value,
            "is_enabled": row.is_enabled,
            "last_row_synced": row.last_row_synced,
            "last_synced_at": row.last_synced_at.isoformat() if row.last_synced_at else None,
            "last_error": row.last_error,
        }
        for row in rows
    ]


@router.post("/sheets")
async def create_binding(
    payload: BindingRequest, session: DbSession, context: Workspace_
) -> dict[str, Any]:
    context.require(Permission.POST_WRITE)
    binding = SheetBinding(
        workspace_id=context.workspace_id,
        name=payload.name,
        spreadsheet_id=payload.spreadsheet_id,
        sheet_name=payload.sheet_name,
        header_row=payload.header_row,
        column_map=payload.column_map,
        mode=payload.mode,
        last_row_synced=payload.header_row,
    )
    session.add(binding)
    await session.commit()
    return {"id": str(binding.id), "name": binding.name}


@router.post("/sheets/{binding_id}/sync")
async def sync_binding(
    binding_id: uuid.UUID, session: DbSession, context: Workspace_
) -> dict[str, Any]:
    context.require(Permission.POST_WRITE)
    binding = await session.get(SheetBinding, binding_id)
    if binding is None or binding.workspace_id != context.workspace_id:
        raise NotFoundError("Sheet binding not found")

    result = await google_service.sync_binding(session, binding_id)
    await session.commit()
    return result


@router.delete("/sheets/{binding_id}", response_model=OkResponse)
async def delete_binding(
    binding_id: uuid.UUID, session: DbSession, context: Workspace_
) -> OkResponse:
    context.require(Permission.POST_WRITE)
    binding = await session.get(SheetBinding, binding_id)
    if binding is None or binding.workspace_id != context.workspace_id:
        raise NotFoundError("Sheet binding not found")
    await session.delete(binding)
    await session.commit()
    return OkResponse()


@router.post("/bulk/csv")
async def bulk_csv(
    session: DbSession,
    context: Workspace_,
    file: UploadFile = File(...),
    dry_run: bool = True,
) -> dict[str, Any]:
    context.require(Permission.POST_WRITE)
    raw = (await file.read()).decode("utf-8-sig", errors="replace")
    header, rows = google_service.parse_csv(raw)
    mapping = google_service.infer_column_map(header)

    if "body" not in mapping:
        raise ValidationError(
            "The file needs a body column (or caption, message, text, content)",
            details={"header": header, "inferred": mapping},
        )

    accounts = (
        await session.scalars(
            select(SocialAccount).where(
                SocialAccount.workspace_id == context.workspace_id,
                SocialAccount.is_enabled.is_(True),
            )
        )
    ).all()
    account_by_platform = {account.platform.value: account.id for account in accounts}

    parsed, rejected = google_service.parse_rows(
        rows, mapping, account_by_platform, context.workspace.timezone
    )

    if dry_run:
        return {
            "dry_run": True,
            "header": header,
            "column_map": mapping,
            "would_create": len(parsed),
            "rejected": rejected,
            "preview": [
                {
                    "title": item["title"],
                    "body": item["master_body"][:120],
                    "scheduled_at": item["scheduled_at"].isoformat()
                    if item["scheduled_at"]
                    else None,
                    "platforms": len(item["account_ids"]),
                }
                for item in parsed[:10]
            ],
        }

    result = await google_service.import_parsed(
        session,
        workspace_id=context.workspace_id,
        author_id=context.user.id,
        parsed=parsed,
        source="csv",
        source_ref=file.filename,
    )
    await session.commit()
    return {"dry_run": False, **result, "rejected": rejected}


oauth_router = APIRouter(prefix="/oauth/google", tags=["google"])


@oauth_router.get("/callback")
async def callback(
    session: DbSession, state: str = "", code: str = "", error: str = ""
) -> RedirectResponse:
    base = settings.frontend_base_url.rstrip("/")
    if error or not state or not code:
        return RedirectResponse(
            f"{base}/settings?google_error={error or 'missing_state_or_code'}", status_code=303
        )
    try:
        await google_service.complete_connect(session, state=state, code=code)
        await session.commit()
    except Exception as exc:
        await session.rollback()
        message = getattr(exc, "message", str(exc))
        return RedirectResponse(f"{base}/settings?google_error={message[:120]}", status_code=303)
    return RedirectResponse(f"{base}/settings?google_connected=1", status_code=303)
