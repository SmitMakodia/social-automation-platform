from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import FileResponse

from app.services import media as media_service

router = APIRouter(prefix="/public/media", tags=["public"])


@router.get("/{storage_key:path}")
async def serve_media(
    storage_key: str,
    exp: int = Query(...),
    sig: str = Query(...),
) -> FileResponse:
    if ".." in storage_key or storage_key.startswith("/"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid key")

    if not media_service.verify_signature(storage_key, exp, sig):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Link expired or signature invalid"
        )

    path = media_service.storage_path(storage_key)
    root = media_service.settings.media_storage_root.resolve()
    try:
        resolved = path.resolve()
        resolved.relative_to(root)
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid key") from exc

    if not resolved.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

    return FileResponse(
        resolved,
        headers={"cache-control": "public, max-age=3600", "x-robots-tag": "noindex"},
    )
