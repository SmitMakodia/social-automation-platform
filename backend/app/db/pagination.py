from __future__ import annotations

import base64
import binascii
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Generic, TypeVar

from sqlalchemy import Select, and_, or_
from sqlalchemy.orm import InstrumentedAttribute

from app.core.errors import ValidationError

T = TypeVar("T")

DEFAULT_LIMIT = 25
MAX_LIMIT = 100


@dataclass(frozen=True, slots=True)
class Cursor:
    sort_value: datetime
    row_id: uuid.UUID

    def encode(self) -> str:
        raw = f"{self.sort_value.astimezone(UTC).isoformat()}|{self.row_id}"
        return base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii").rstrip("=")

    @classmethod
    def decode(cls, token: str) -> Cursor:
        try:
            padded = token + "=" * (-len(token) % 4)
            raw = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
            iso, row_id = raw.split("|", 1)
            return cls(datetime.fromisoformat(iso), uuid.UUID(row_id))
        except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
            raise ValidationError("Invalid pagination cursor", details={"cursor": token}) from exc


@dataclass(slots=True)
class Page(Generic[T]):
    items: list[T]
    next_cursor: str | None
    has_more: bool

    def to_dict(self, serializer: Any) -> dict[str, Any]:
        return {
            "items": [serializer(item) for item in self.items],
            "next_cursor": self.next_cursor,
            "has_more": self.has_more,
        }


def clamp_limit(limit: int | None) -> int:
    if limit is None:
        return DEFAULT_LIMIT
    if limit < 1:
        raise ValidationError("limit must be at least 1", details={"limit": limit})
    return min(limit, MAX_LIMIT)


def apply_keyset(
    statement: Select,
    sort_column: InstrumentedAttribute,
    id_column: InstrumentedAttribute,
    cursor: str | None,
    limit: int,
    descending: bool = True,
) -> Select:
    if cursor:
        decoded = Cursor.decode(cursor)
        if descending:
            predicate = or_(
                sort_column < decoded.sort_value,
                and_(sort_column == decoded.sort_value, id_column < decoded.row_id),
            )
        else:
            predicate = or_(
                sort_column > decoded.sort_value,
                and_(sort_column == decoded.sort_value, id_column > decoded.row_id),
            )
        statement = statement.where(predicate)

    order = (
        (sort_column.desc(), id_column.desc())
        if descending
        else (sort_column.asc(), id_column.asc())
    )
    return statement.order_by(*order).limit(limit + 1)


def build_page(
    rows: list[T],
    limit: int,
    sort_attr: str = "created_at",
    id_attr: str = "id",
) -> Page[T]:
    has_more = len(rows) > limit
    items = rows[:limit]
    next_cursor = None
    if has_more and items:
        last = items[-1]
        next_cursor = Cursor(getattr(last, sort_attr), getattr(last, id_attr)).encode()
    return Page(items=items, next_cursor=next_cursor, has_more=has_more)


def _self_check() -> None:
    from types import SimpleNamespace

    now = datetime(2026, 8, 12, 10, 30, 0, tzinfo=UTC)
    row_id = uuid.uuid4()

    token = Cursor(now, row_id).encode()
    assert "=" not in token
    decoded = Cursor.decode(token)
    assert decoded.row_id == row_id
    assert decoded.sort_value == now

    for bad in ("not-base64!!", "", base64.urlsafe_b64encode(b"nopipe").decode()):
        try:
            Cursor.decode(bad)
        except ValidationError:
            pass
        else:
            raise AssertionError(f"malformed cursor must be rejected: {bad!r}")

    assert clamp_limit(None) == DEFAULT_LIMIT
    assert clamp_limit(5) == 5
    assert clamp_limit(10_000) == MAX_LIMIT
    try:
        clamp_limit(0)
    except ValidationError:
        pass
    else:
        raise AssertionError("limit 0 must be rejected")

    rows = [SimpleNamespace(created_at=now, id=uuid.uuid4()) for _ in range(4)]
    full = build_page(rows, limit=3)
    assert full.has_more is True
    assert len(full.items) == 3
    assert full.next_cursor is not None
    assert Cursor.decode(full.next_cursor).row_id == rows[2].id

    partial = build_page(rows[:2], limit=3)
    assert partial.has_more is False
    assert partial.next_cursor is None

    assert build_page([], limit=3).next_cursor is None

    print("pagination self-check passed")


if __name__ == "__main__":
    _self_check()
