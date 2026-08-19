from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.errors import ValidationError

_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4, hash_len=32, salt_len=16)

MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 200
TOKEN_BYTES = 32
MAX_FAILED_LOGINS = 8
LOCKOUT_MINUTES = 15


def hash_password(password: str) -> str:
    validate_password_strength(password)
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def validate_password_strength(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValidationError(
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters",
            details={"field": "password"},
        )
    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValidationError(
            f"Password must be at most {MAX_PASSWORD_LENGTH} characters",
            details={"field": "password"},
        )
    if password.isdigit() or password.isalpha():
        raise ValidationError(
            "Password must mix letters with numbers or symbols",
            details={"field": "password"},
        )


def generate_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(TOKEN_BYTES)
    return raw, hash_token(raw)


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def constant_time_equals(left: str, right: str) -> bool:
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


def sign_payload(payload: str, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def verify_signature(payload: str, signature: str, secret: str) -> bool:
    return hmac.compare_digest(sign_payload(payload, secret), signature)


def is_locked_out(failed_count: int, locked_until: datetime | None) -> bool:
    if locked_until is None:
        return False
    return failed_count >= MAX_FAILED_LOGINS and locked_until > datetime.now(UTC)


def next_lockout(failed_count: int) -> datetime | None:
    if failed_count < MAX_FAILED_LOGINS:
        return None
    return datetime.now(UTC) + timedelta(minutes=LOCKOUT_MINUTES)


def _self_check() -> None:
    password = "correct-horse-9-battery"
    stored = hash_password(password)
    assert stored.startswith("$argon2")
    assert password not in stored
    assert verify_password(password, stored) is True
    assert verify_password("wrong-horse-9-battery", stored) is False
    assert verify_password(password, "not-a-hash") is False
    assert hash_password(password) != stored

    for weak in ("short1!", "1234567890123", "abcdefghijklmn", "x" * 300):
        try:
            hash_password(weak)
        except ValidationError:
            pass
        else:
            raise AssertionError(f"weak password accepted: {weak!r}")

    raw, digest = generate_token()
    assert len(raw) >= 40
    assert hash_token(raw) == digest
    assert digest != raw
    assert generate_token()[0] != generate_token()[0]

    assert constant_time_equals("abc", "abc") is True
    assert constant_time_equals("abc", "abd") is False

    signature = sign_payload("body", "secret")
    assert verify_signature("body", signature, "secret") is True
    assert verify_signature("body", signature, "other-secret") is False
    assert verify_signature("tampered", signature, "secret") is False

    future = datetime.now(UTC) + timedelta(minutes=5)
    past = datetime.now(UTC) - timedelta(minutes=5)
    assert is_locked_out(MAX_FAILED_LOGINS, future) is True
    assert is_locked_out(MAX_FAILED_LOGINS, past) is False
    assert is_locked_out(1, future) is False
    assert is_locked_out(MAX_FAILED_LOGINS, None) is False
    assert next_lockout(1) is None
    assert next_lockout(MAX_FAILED_LOGINS) is not None

    print("security self-check passed")


if __name__ == "__main__":
    _self_check()
