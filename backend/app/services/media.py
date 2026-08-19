from __future__ import annotations

import hashlib
import hmac
import json
import shutil
import subprocess
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.core.log import get_logger
from app.models.enums import MediaKind, MediaSource, Platform
from app.models.media import MediaAsset, MediaFolder
from app.platforms.capabilities import MediaCandidate, manifest_for
from app.platforms.capabilities import validate as validate_capability

logger = get_logger("media")

CHUNK_BYTES = 1024 * 1024

IMAGE_MIME = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "gif": "image/gif",
    "webp": "image/webp",
}
VIDEO_MIME = {
    "mp4": "video/mp4",
    "mov": "video/quicktime",
    "webm": "video/webm",
    "m4v": "video/x-m4v",
    "avi": "video/x-msvideo",
    "mkv": "video/x-matroska",
}


def classify(filename: str) -> tuple[MediaKind, str]:
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if extension in IMAGE_MIME:
        return MediaKind.IMAGE, IMAGE_MIME[extension]
    if extension in VIDEO_MIME:
        return MediaKind.VIDEO, VIDEO_MIME[extension]
    raise ValidationError(
        f"Unsupported file type: {extension or 'unknown'}",
        details={"accepted": sorted(IMAGE_MIME) + sorted(VIDEO_MIME)},
    )


def storage_path(storage_key: str) -> Path:
    return settings.media_storage_root / storage_key


def _write_stream(source: BinaryIO, destination: Path) -> tuple[int, str]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    total = 0
    with destination.open("wb") as handle:
        while True:
            chunk = source.read(CHUNK_BYTES)
            if not chunk:
                break
            total += len(chunk)
            if total > settings.media_max_upload_bytes:
                handle.close()
                destination.unlink(missing_ok=True)
                raise ValidationError(
                    f"File exceeds the {settings.media_max_upload_bytes // 1048576} MB upload limit"
                )
            digest.update(chunk)
            handle.write(chunk)
    return total, digest.hexdigest()


def _probe_image(path: Path) -> dict[str, object]:
    try:
        from PIL import Image

        with Image.open(path) as image:
            return {"width": image.width, "height": image.height, "format": image.format}
    except Exception as exc:
        logger.warning("image_probe_failed", error=str(exc))
        return {}


def _probe_video(path: Path) -> dict[str, object]:
    if shutil.which("ffprobe") is None:
        return {"probe_unavailable": True}
    try:
        output = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height,codec_name,avg_frame_rate:format=duration",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        )
        parsed = json.loads(output.stdout)
        stream = (parsed.get("streams") or [{}])[0]
        duration = float(parsed.get("format", {}).get("duration", 0) or 0)
        rate = stream.get("avg_frame_rate", "0/1")
        try:
            numerator, denominator = rate.split("/")
            frame_rate = round(float(numerator) / float(denominator), 2) if float(denominator) else None
        except (ValueError, ZeroDivisionError):
            frame_rate = None
        return {
            "width": stream.get("width"),
            "height": stream.get("height"),
            "duration_ms": int(duration * 1000),
            "video_codec": stream.get("codec_name"),
            "frame_rate": frame_rate,
        }
    except Exception as exc:
        logger.warning("video_probe_failed", error=str(exc))
        return {"probe_unavailable": True}


def sign_key(storage_key: str, expires_at: int) -> str:
    payload = f"{storage_key}:{expires_at}"
    return hmac.new(
        settings.app_secret_key.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256
    ).hexdigest()[:32]


def verify_signature(storage_key: str, expires_at: int, signature: str) -> bool:
    if expires_at < int(datetime.now(UTC).timestamp()):
        return False
    return hmac.compare_digest(sign_key(storage_key, expires_at), signature)


def public_url_for(storage_key: str, ttl_seconds: int | None = None) -> tuple[str, datetime]:
    ttl = ttl_seconds or settings.media_signed_url_ttl_seconds
    expires = datetime.now(UTC) + timedelta(seconds=ttl)
    stamp = int(expires.timestamp())
    signature = sign_key(storage_key, stamp)
    base = settings.media_public_base_url.rstrip("/")
    return f"{base}/{storage_key}?exp={stamp}&sig={signature}", expires


async def ensure_public_url(session: AsyncSession, asset: MediaAsset) -> str:
    fresh_enough = (
        asset.public_url
        and asset.public_url_expires_at
        and asset.public_url_expires_at > datetime.now(UTC) + timedelta(hours=1)
    )
    if fresh_enough:
        return asset.public_url
    url, expires = public_url_for(asset.storage_key)
    asset.public_url = url
    asset.public_url_expires_at = expires
    return url


async def create_from_stream(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    filename: str,
    stream: BinaryIO,
    uploaded_by_id: uuid.UUID | None = None,
    folder_id: uuid.UUID | None = None,
    source: MediaSource = MediaSource.UPLOAD,
    drive_file_id: str | None = None,
    alt_text: str | None = None,
) -> MediaAsset:
    kind, mime_type = classify(filename)
    temp_key = f"{workspace_id}/tmp/{uuid.uuid4().hex}"
    temp_path = storage_path(temp_key)

    byte_size, checksum = _write_stream(stream, temp_path)
    if byte_size == 0:
        temp_path.unlink(missing_ok=True)
        raise ValidationError("Uploaded file is empty")

    existing = await session.scalar(
        select(MediaAsset).where(
            MediaAsset.workspace_id == workspace_id,
            MediaAsset.checksum_sha256 == checksum,
            MediaAsset.deleted_at.is_(None),
        )
    )
    if existing is not None:
        temp_path.unlink(missing_ok=True)
        logger.info("media_deduped", checksum=checksum[:12], asset_id=str(existing.id))
        return existing

    final_key = f"{workspace_id}/{checksum[:2]}/{checksum}"
    final_path = storage_path(final_key)
    final_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path.replace(final_path)

    probe = _probe_image(final_path) if kind is MediaKind.IMAGE else _probe_video(final_path)
    width = probe.get("width")
    height = probe.get("height")

    asset = MediaAsset(
        workspace_id=workspace_id,
        folder_id=folder_id,
        source=source,
        kind=kind,
        filename=filename[:320],
        storage_key=final_key,
        mime_type=mime_type,
        byte_size=byte_size,
        checksum_sha256=checksum,
        width=width,
        height=height,
        duration_ms=probe.get("duration_ms"),
        aspect_ratio=round(width / height, 4) if width and height else None,
        video_codec=probe.get("video_codec"),
        frame_rate=probe.get("frame_rate"),
        alt_text=alt_text,
        drive_file_id=drive_file_id,
        uploaded_by_id=uploaded_by_id,
        probe_json={k: v for k, v in probe.items() if v is not None},
    )
    url, expires = public_url_for(final_key)
    asset.public_url = url
    asset.public_url_expires_at = expires

    session.add(asset)
    await session.flush()
    return asset


def to_candidate(asset: MediaAsset) -> MediaCandidate:
    return MediaCandidate(
        kind=asset.kind.value,
        mime_type=asset.mime_type,
        byte_size=asset.byte_size,
        width=asset.width,
        height=asset.height,
        duration_ms=asset.duration_ms,
        public_url=asset.public_url,
        filename=asset.filename,
    )


def fitness(asset: MediaAsset) -> dict[str, list[dict[str, object]]]:
    result: dict[str, list[dict[str, object]]] = {}
    candidate = to_candidate(asset)
    for platform in Platform:
        manifest = manifest_for(platform)
        spec = manifest.media.image if asset.kind is MediaKind.IMAGE else manifest.media.video
        if spec is None:
            result[platform.value] = [
                {"severity": "error", "code": "media_kind_unsupported", "message": "Not accepted"}
            ]
            continue
        issues = validate_capability(
            platform,
            body="placeholder body",
            media=[candidate],
            title="placeholder title",
            options={
                key: (rule.get("choices") or ["placeholder"])[0]
                for key, rule in manifest.option_schema.items()
                if rule.get("required")
            },
            publish_target_id="placeholder",
        )
        media_issues = [i.as_dict() for i in issues if i.field.startswith("media")]
        result[platform.value] = media_issues
    return result


async def get_asset(
    session: AsyncSession, *, workspace_id: uuid.UUID, asset_id: uuid.UUID
) -> MediaAsset:
    asset = await session.scalar(
        select(MediaAsset).where(
            MediaAsset.id == asset_id,
            MediaAsset.workspace_id == workspace_id,
            MediaAsset.deleted_at.is_(None),
        )
    )
    if asset is None:
        raise NotFoundError("Media asset not found")
    return asset


async def soft_delete(session: AsyncSession, asset: MediaAsset) -> None:
    if asset.usage_count > 0:
        raise ConflictError(
            "This asset is attached to posts. Remove it from them before deleting.",
            details={"usage_count": asset.usage_count},
        )
    asset.deleted_at = datetime.now(UTC)


async def create_folder(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    name: str,
    parent_id: uuid.UUID | None = None,
) -> MediaFolder:
    existing = await session.scalar(
        select(MediaFolder).where(
            MediaFolder.workspace_id == workspace_id,
            MediaFolder.parent_id == parent_id,
            MediaFolder.name == name,
        )
    )
    if existing is not None:
        return existing
    folder = MediaFolder(workspace_id=workspace_id, name=name, parent_id=parent_id)
    session.add(folder)
    await session.flush()
    return folder
