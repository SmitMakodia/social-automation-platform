from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import MediaKind, MediaSource
from app.schemas.common import ApiModel


class MediaFolderOut(ApiModel):
    id: uuid.UUID
    name: str
    parent_id: uuid.UUID | None = None
    created_at: datetime


class CreateFolderRequest(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    parent_id: uuid.UUID | None = None


class MediaAssetOut(ApiModel):
    id: uuid.UUID
    folder_id: uuid.UUID | None = None
    source: MediaSource
    kind: MediaKind
    filename: str
    mime_type: str
    byte_size: int
    checksum_sha256: str
    width: int | None = None
    height: int | None = None
    duration_ms: int | None = None
    aspect_ratio: float | None = None
    alt_text: str | None = None
    tags: list[str] = Field(default_factory=list)
    public_url: str | None = None
    public_url_expires_at: datetime | None = None
    usage_count: int
    created_at: datetime


class MediaAssetDetail(MediaAssetOut):
    fitness: dict[str, list[dict]] = Field(default_factory=dict)
    probe_json: dict = Field(default_factory=dict)


class UpdateAssetRequest(BaseModel):
    alt_text: str | None = Field(default=None, max_length=1000)
    tags: list[str] | None = None
    folder_id: uuid.UUID | None = None


class ImportFromUrlRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    filename: str | None = Field(default=None, max_length=320)
    folder_id: uuid.UUID | None = None
    alt_text: str | None = Field(default=None, max_length=1000)
