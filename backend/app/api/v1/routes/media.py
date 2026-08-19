from __future__ import annotations

import uuid
from io import BytesIO

import httpx
from fastapi import APIRouter, File, Form, UploadFile
from sqlalchemy import select

from app.api.deps import DbSession, Workspace_
from app.core.errors import ValidationError
from app.core.rbac import Permission
from app.db.pagination import apply_keyset, build_page, clamp_limit
from app.models.enums import MediaKind, MediaSource
from app.models.media import MediaAsset, MediaFolder
from app.schemas.common import OkResponse, PageResponse
from app.schemas.media import (
    CreateFolderRequest,
    ImportFromUrlRequest,
    MediaAssetDetail,
    MediaAssetOut,
    MediaFolderOut,
    UpdateAssetRequest,
)
from app.services import media as media_service

router = APIRouter(prefix="/media", tags=["media"])

MAX_REMOTE_BYTES = 512 * 1024 * 1024


@router.get("/folders", response_model=list[MediaFolderOut])
async def list_folders(session: DbSession, context: Workspace_) -> list[MediaFolderOut]:
    context.require(Permission.MEDIA_READ)
    rows = (
        await session.scalars(
            select(MediaFolder)
            .where(MediaFolder.workspace_id == context.workspace_id)
            .order_by(MediaFolder.name)
        )
    ).all()
    return [MediaFolderOut.model_validate(row) for row in rows]


@router.post("/folders", response_model=MediaFolderOut)
async def create_folder(
    payload: CreateFolderRequest, session: DbSession, context: Workspace_
) -> MediaFolderOut:
    context.require(Permission.MEDIA_WRITE)
    folder = await media_service.create_folder(
        session,
        workspace_id=context.workspace_id,
        name=payload.name,
        parent_id=payload.parent_id,
    )
    await session.commit()
    return MediaFolderOut.model_validate(folder)


@router.get("", response_model=PageResponse[MediaAssetOut])
async def list_assets(
    session: DbSession,
    context: Workspace_,
    cursor: str | None = None,
    limit: int = 25,
    kind: MediaKind | None = None,
    folder_id: uuid.UUID | None = None,
    search: str | None = None,
) -> PageResponse[MediaAssetOut]:
    context.require(Permission.MEDIA_READ)
    bounded = clamp_limit(limit)

    statement = select(MediaAsset).where(
        MediaAsset.workspace_id == context.workspace_id,
        MediaAsset.deleted_at.is_(None),
    )
    if kind is not None:
        statement = statement.where(MediaAsset.kind == kind)
    if folder_id is not None:
        statement = statement.where(MediaAsset.folder_id == folder_id)
    if search:
        statement = statement.where(MediaAsset.filename.ilike(f"%{search.strip()}%"))

    statement = apply_keyset(
        statement, MediaAsset.created_at, MediaAsset.id, cursor, bounded
    )
    rows = list((await session.scalars(statement)).all())
    page = build_page(rows, bounded)
    return PageResponse[MediaAssetOut](
        items=[MediaAssetOut.model_validate(row) for row in page.items],
        next_cursor=page.next_cursor,
        has_more=page.has_more,
    )


@router.post("/upload", response_model=MediaAssetDetail)
async def upload(
    session: DbSession,
    context: Workspace_,
    file: UploadFile = File(...),
    folder_id: uuid.UUID | None = Form(default=None),
    alt_text: str | None = Form(default=None),
) -> MediaAssetDetail:
    context.require(Permission.MEDIA_WRITE)
    if not file.filename:
        raise ValidationError("A filename is required")

    asset = await media_service.create_from_stream(
        session,
        workspace_id=context.workspace_id,
        filename=file.filename,
        stream=file.file,
        uploaded_by_id=context.user.id,
        folder_id=folder_id,
        alt_text=alt_text,
    )
    await session.commit()
    return MediaAssetDetail(
        **MediaAssetOut.model_validate(asset).model_dump(),
        fitness=media_service.fitness(asset),
        probe_json=asset.probe_json,
    )


@router.post("/import-url", response_model=MediaAssetDetail)
async def import_from_url(
    payload: ImportFromUrlRequest, session: DbSession, context: Workspace_
) -> MediaAssetDetail:
    context.require(Permission.MEDIA_WRITE)
    if not payload.url.lower().startswith("https://"):
        raise ValidationError("Only HTTPS sources are accepted")

    async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
        response = await client.get(payload.url)
        if response.status_code >= 400:
            raise ValidationError(
                f"Source returned HTTP {response.status_code}", details={"url": payload.url}
            )
        content = response.content
        if len(content) > MAX_REMOTE_BYTES:
            raise ValidationError("Remote file is too large to import")

    filename = payload.filename or payload.url.rsplit("/", 1)[-1].split("?")[0] or "import"
    asset = await media_service.create_from_stream(
        session,
        workspace_id=context.workspace_id,
        filename=filename,
        stream=BytesIO(content),
        uploaded_by_id=context.user.id,
        folder_id=payload.folder_id,
        source=MediaSource.URL,
        alt_text=payload.alt_text,
    )
    await session.commit()
    return MediaAssetDetail(
        **MediaAssetOut.model_validate(asset).model_dump(),
        fitness=media_service.fitness(asset),
        probe_json=asset.probe_json,
    )


@router.get("/{asset_id}", response_model=MediaAssetDetail)
async def read_asset(
    asset_id: uuid.UUID, session: DbSession, context: Workspace_
) -> MediaAssetDetail:
    context.require(Permission.MEDIA_READ)
    asset = await media_service.get_asset(
        session, workspace_id=context.workspace_id, asset_id=asset_id
    )
    await media_service.ensure_public_url(session, asset)
    await session.commit()
    return MediaAssetDetail(
        **MediaAssetOut.model_validate(asset).model_dump(),
        fitness=media_service.fitness(asset),
        probe_json=asset.probe_json,
    )


@router.patch("/{asset_id}", response_model=MediaAssetOut)
async def update_asset(
    asset_id: uuid.UUID,
    payload: UpdateAssetRequest,
    session: DbSession,
    context: Workspace_,
) -> MediaAssetOut:
    context.require(Permission.MEDIA_WRITE)
    asset = await media_service.get_asset(
        session, workspace_id=context.workspace_id, asset_id=asset_id
    )
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(asset, field, value)
    await session.commit()
    return MediaAssetOut.model_validate(asset)


@router.delete("/{asset_id}", response_model=OkResponse)
async def delete_asset(
    asset_id: uuid.UUID, session: DbSession, context: Workspace_
) -> OkResponse:
    context.require(Permission.MEDIA_DELETE)
    asset = await media_service.get_asset(
        session, workspace_id=context.workspace_id, asset_id=asset_id
    )
    await media_service.soft_delete(session, asset)
    await session.commit()
    return OkResponse()


@router.post("/{asset_id}/refresh-url", response_model=MediaAssetOut)
async def refresh_public_url(
    asset_id: uuid.UUID, session: DbSession, context: Workspace_
) -> MediaAssetOut:
    context.require(Permission.MEDIA_WRITE)
    asset = await media_service.get_asset(
        session, workspace_id=context.workspace_id, asset_id=asset_id
    )
    url, expires = media_service.public_url_for(asset.storage_key)
    asset.public_url = url
    asset.public_url_expires_at = expires
    await session.commit()
    return MediaAssetOut.model_validate(asset)
