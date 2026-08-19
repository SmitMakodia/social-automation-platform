from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.encryption import get_cipher
from app.core.log import get_logger
from app.models.connections import OAuthToken, SocialAccount
from app.models.enums import AccountHealth, ErrorClass
from app.platforms import registry
from app.platforms.base import PlatformError, TokenBundle

logger = get_logger("tokens")

MAX_REFRESH_FAILURES = 3


async def load_record(session: AsyncSession, account: SocialAccount) -> OAuthToken | None:
    return await session.scalar(
        select(OAuthToken).where(OAuthToken.social_account_id == account.id)
    )


def _aad(account_id) -> str:
    return f"social_account:{account_id}"


def store_bundle(
    account: SocialAccount, bundle: TokenBundle, existing: OAuthToken | None = None
) -> OAuthToken:
    cipher = get_cipher()
    aad = _aad(account.id)

    record = existing or OAuthToken(social_account_id=account.id)
    record.access_token_encrypted = cipher.encrypt(bundle.access_token, aad=aad)
    record.refresh_token_encrypted = (
        cipher.encrypt(bundle.refresh_token, aad=aad) if bundle.refresh_token else None
    )
    record.token_type = bundle.token_type
    record.expires_at = bundle.expires_at
    record.refresh_expires_at = bundle.refresh_expires_at
    record.key_fingerprint = cipher.key_fingerprint
    record.refresh_failures = 0
    record.last_refreshed_at = datetime.now(UTC)
    return record


def load_bundle(account: SocialAccount, record: OAuthToken) -> TokenBundle:
    cipher = get_cipher()
    aad = _aad(account.id)
    return TokenBundle(
        access_token=cipher.decrypt(record.access_token_encrypted, aad=aad),
        refresh_token=(
            cipher.decrypt(record.refresh_token_encrypted, aad=aad)
            if record.refresh_token_encrypted
            else None
        ),
        token_type=record.token_type,
        expires_at=record.expires_at,
        refresh_expires_at=record.refresh_expires_at,
        scopes=list(account.granted_scopes or []),
    )


async def usable_bundle(
    session: AsyncSession, account: SocialAccount, *, auto_refresh: bool = True
) -> TokenBundle:
    record = await load_record(session, account)
    if record is None:
        raise PlatformError(
            f"No stored credentials for {account.handle}",
            error_class=ErrorClass.AUTH_EXPIRED,
        )

    bundle = load_bundle(account, record)
    if auto_refresh and bundle.is_expiring_within(settings.token_refresh_margin_minutes):
        bundle = await refresh_account(session, account, record, bundle)
    return bundle


async def refresh_account(
    session: AsyncSession,
    account: SocialAccount,
    record: OAuthToken,
    bundle: TokenBundle | None = None,
) -> TokenBundle:
    adapter = registry.adapter_for(account.platform)
    current = bundle or load_bundle(account, record)

    try:
        refreshed = await adapter.refresh(current)
    except PlatformError as exc:
        record.refresh_failures += 1
        logger.warning(
            "token_refresh_failed",
            platform=account.platform.value,
            account=account.handle,
            failures=record.refresh_failures,
            error=exc.message,
        )
        if record.refresh_failures >= MAX_REFRESH_FAILURES:
            account.health = AccountHealth.NEEDS_RECONNECT
            account.health_detail = f"Token refresh failed {record.refresh_failures} times"
        raise

    store_bundle(account, refreshed, record)
    account.health = AccountHealth.HEALTHY
    account.health_detail = None
    logger.info("token_refreshed", platform=account.platform.value, account=account.handle)
    return refreshed


def expiry_state(record: OAuthToken | None) -> str:
    if record is None:
        return "missing"
    if record.expires_at is None:
        return "long_lived"
    remaining = (record.expires_at - datetime.now(UTC)).total_seconds()
    if remaining <= 0:
        return "expired"
    if remaining <= settings.token_refresh_margin_minutes * 60:
        return "expiring_soon"
    return "valid"
