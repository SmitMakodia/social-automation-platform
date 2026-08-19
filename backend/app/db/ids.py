from __future__ import annotations

import os
import time
import uuid

_TIMESTAMP_BYTES = 6


def uuid7() -> uuid.UUID:
    unix_ms = time.time_ns() // 1_000_000
    raw = bytearray(unix_ms.to_bytes(_TIMESTAMP_BYTES, "big") + os.urandom(10))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return uuid.UUID(bytes=bytes(raw))


def uuid7_timestamp_ms(value: uuid.UUID) -> int:
    return int.from_bytes(value.bytes[:_TIMESTAMP_BYTES], "big")


def _self_check() -> None:
    value = uuid7()
    assert value.version == 7
    assert value.variant == uuid.RFC_4122

    now_ms = time.time_ns() // 1_000_000
    assert abs(uuid7_timestamp_ms(value) - now_ms) < 1000

    batch = [uuid7() for _ in range(200)]
    assert len(set(batch)) == 200

    time.sleep(0.005)
    later = uuid7()
    assert later.bytes[:_TIMESTAMP_BYTES] > batch[0].bytes[:_TIMESTAMP_BYTES]

    assert str(later) > str(batch[0])
    assert all(uuid.UUID(str(v)) == v for v in batch)

    print("uuid7 self-check passed")


if __name__ == "__main__":
    _self_check()
