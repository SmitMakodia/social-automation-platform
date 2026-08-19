from __future__ import annotations

import base64
import hashlib
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.errors import AppError

KEY_VERSION = "v1"
NONCE_BYTES = 12


class DecryptionError(AppError):
    status_code = 500
    code = "decryption_failed"


def _derive_key(raw: str) -> bytes:
    if not raw:
        raise AppError("APP_ENCRYPTION_KEY is not set", code="encryption_key_missing", status_code=500)
    try:
        decoded = base64.b64decode(raw, validate=True)
        if len(decoded) == 32:
            return decoded
    except Exception:
        pass
    return hashlib.sha256(raw.encode("utf-8")).digest()


class TokenCipher:
    __slots__ = ("_aead", "_fingerprint")

    def __init__(self, raw_key: str) -> None:
        key = _derive_key(raw_key)
        self._aead = AESGCM(key)
        self._fingerprint = hashlib.sha256(key).hexdigest()[:12]

    @property
    def key_fingerprint(self) -> str:
        return self._fingerprint

    def encrypt(self, plaintext: str, aad: str = "") -> str:
        nonce = os.urandom(NONCE_BYTES)
        blob = self._aead.encrypt(nonce, plaintext.encode("utf-8"), aad.encode("utf-8"))
        return f"{KEY_VERSION}:{base64.b64encode(nonce + blob).decode('ascii')}"

    def decrypt(self, ciphertext: str, aad: str = "") -> str:
        try:
            version, payload = ciphertext.split(":", 1)
        except ValueError as exc:
            raise DecryptionError("Malformed ciphertext") from exc
        if version != KEY_VERSION:
            raise DecryptionError(f"Unsupported key version: {version}")
        try:
            raw = base64.b64decode(payload, validate=True)
            nonce, blob = raw[:NONCE_BYTES], raw[NONCE_BYTES:]
            return self._aead.decrypt(nonce, blob, aad.encode("utf-8")).decode("utf-8")
        except (InvalidTag, ValueError) as exc:
            raise DecryptionError("Ciphertext failed authentication") from exc


_cipher: TokenCipher | None = None


def get_cipher() -> TokenCipher:
    global _cipher
    if _cipher is None:
        from app.core.config import settings

        _cipher = TokenCipher(settings.app_encryption_key or settings.app_secret_key)
    return _cipher


def secret_fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]


def mask_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:3]}{'*' * 8}{value[-3:]}"


def _self_check() -> None:
    cipher = TokenCipher(base64.b64encode(os.urandom(32)).decode("ascii"))

    secret = "ya29.a0AfH6SMB-example-refresh-token"
    blob = cipher.encrypt(secret, aad="account:123")
    assert blob.startswith("v1:")
    assert secret not in blob
    assert cipher.decrypt(blob, aad="account:123") == secret

    try:
        cipher.decrypt(blob, aad="account:456")
    except DecryptionError:
        pass
    else:
        raise AssertionError("aad mismatch must fail: ciphertext is swappable between records")

    tampered = list(base64.b64decode(blob.split(":", 1)[1]))
    tampered[-1] ^= 0xFF
    forged = f"v1:{base64.b64encode(bytes(tampered)).decode('ascii')}"
    try:
        cipher.decrypt(forged, aad="account:123")
    except DecryptionError:
        pass
    else:
        raise AssertionError("tampered ciphertext must fail authentication")

    assert cipher.encrypt(secret) != cipher.encrypt(secret)
    assert mask_secret("abcdefghijklmnop") == "abc********nop"
    assert mask_secret("short") == "*****"
    assert TokenCipher("passphrase").key_fingerprint == TokenCipher("passphrase").key_fingerprint

    print("encryption self-check passed")


if __name__ == "__main__":
    _self_check()
