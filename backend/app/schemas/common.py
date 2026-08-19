from __future__ import annotations

import uuid
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class ApiModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class PageResponse(BaseModel, Generic[T]):
    items: list[T]
    next_cursor: str | None = None
    has_more: bool = False


class IdResponse(BaseModel):
    id: uuid.UUID


class OkResponse(BaseModel):
    ok: bool = True


class CountResponse(BaseModel):
    count: int


class PageQuery(BaseModel):
    cursor: str | None = None
    limit: int = Field(default=25, ge=1, le=100)
