from __future__ import annotations

import csv
import io
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import cache
from app.core.config import settings
from app.core.encryption import get_cipher
from app.core.errors import NotConfiguredError, NotFoundError, UpstreamError, ValidationError
from app.core.log import get_logger
from app.models.connections import GoogleConnection, SocialAccount
from app.models.enums import MediaSource, SheetSyncMode
from app.models.operations import SheetBinding
from app.services import media as media_service
from app.services import posts as post_service

logger = get_logger("google")

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
DRIVE_FILES = "https://www.googleapis.com/drive/v3/files"
SHEETS_VALUES = "https://sheets.googleapis.com/v4/spreadsheets"

SCOPES = [
    "https://www.googleapis.com/auth/drive.readonly",
    "https://www.googleapis.com/auth/spreadsheets.readonly",
    "openid",
    "email",
]

STATE_PREFIX = "google:state:"
STATE_TTL_SECONDS = 900

COLUMN_KEYS = (
    "date",
    "time",
    "title",
    "body",
    "media_url",
    "campaign",
    "timezone",
    *(f"platform_{name}" for name in (
        "facebook",
        "instagram",
        "threads",
        "linkedin",
        "x",
        "youtube",
        "tiktok",
        "pinterest",
        "reddit",
    )),
)


def _aad(workspace_id: uuid.UUID) -> str:
    return f"google_connection:{workspace_id}"


def configured() -> bool:
    return settings.platform_credentials("google").configured


def authorize_url(state: str) -> str:
    if not configured():
        raise NotConfiguredError(
            "Google is not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env."
        )
    credentials = settings.platform_credentials("google")
    query = urlencode(
        {
            "client_id": credentials.client_id,
            "redirect_uri": settings.redirect_uri(credentials.redirect_path),
            "response_type": "code",
            "scope": " ".join(SCOPES),
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "true",
            "state": state,
        }
    )
    return f"{AUTH_URL}?{query}"


async def begin_connect(workspace_id: uuid.UUID, user_id: uuid.UUID) -> str:
    nonce = secrets.token_urlsafe(24)
    await cache.set_json(
        f"{STATE_PREFIX}{nonce}",
        {"workspace_id": str(workspace_id), "user_id": str(user_id)},
        STATE_TTL_SECONDS,
    )
    return authorize_url(nonce)


async def complete_connect(session: AsyncSession, *, state: str, code: str) -> GoogleConnection:
    stored = await cache.take_json(f"{STATE_PREFIX}{state}")
    if stored is None:
        raise ValidationError("That Google connection link expired. Start again.")

    workspace_id = uuid.UUID(stored["workspace_id"])
    credentials = settings.platform_credentials("google")

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            TOKEN_URL,
            data={
                "code": code,
                "client_id": credentials.client_id,
                "client_secret": credentials.client_secret,
                "redirect_uri": settings.redirect_uri(credentials.redirect_path),
                "grant_type": "authorization_code",
            },
        )
    if response.status_code >= 400:
        raise UpstreamError(
            "Google rejected the authorization code", details={"body": response.text[:400]}
        )

    payload = response.json()
    refresh_token = payload.get("refresh_token")
    if not refresh_token:
        raise ValidationError(
            "Google did not return a refresh token. Remove the app from your Google account "
            "permissions and connect again so consent is re-prompted."
        )

    profile_email = ""
    async with httpx.AsyncClient(timeout=20) as client:
        info = await client.get(
            "https://www.googleapis.com/oauth2/v2/userinfo",
            headers={"authorization": f"Bearer {payload['access_token']}"},
        )
        if info.status_code < 400:
            profile_email = info.json().get("email", "")

    cipher = get_cipher()
    aad = _aad(workspace_id)

    connection = await session.scalar(
        select(GoogleConnection).where(GoogleConnection.workspace_id == workspace_id)
    )
    if connection is None:
        connection = GoogleConnection(workspace_id=workspace_id, email=profile_email)
        session.add(connection)

    connection.email = profile_email or connection.email
    connection.refresh_token_encrypted = cipher.encrypt(refresh_token, aad=aad)
    connection.access_token_encrypted = cipher.encrypt(payload["access_token"], aad=aad)
    connection.expires_at = datetime.now(UTC) + timedelta(seconds=int(payload.get("expires_in", 3600)))
    connection.granted_scopes = payload.get("scope", "").split()
    connection.key_fingerprint = cipher.key_fingerprint
    connection.connected_by_id = uuid.UUID(stored["user_id"])
    await session.flush()
    return connection


async def access_token(session: AsyncSession, workspace_id: uuid.UUID) -> str:
    connection = await session.scalar(
        select(GoogleConnection).where(GoogleConnection.workspace_id == workspace_id)
    )
    if connection is None:
        raise NotFoundError("Google is not connected for this workspace")

    cipher = get_cipher()
    aad = _aad(workspace_id)

    if (
        connection.access_token_encrypted
        and connection.expires_at
        and connection.expires_at > datetime.now(UTC) + timedelta(minutes=2)
    ):
        return cipher.decrypt(connection.access_token_encrypted, aad=aad)

    credentials = settings.platform_credentials("google")
    refresh_token = cipher.decrypt(connection.refresh_token_encrypted, aad=aad)

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            TOKEN_URL,
            data={
                "refresh_token": refresh_token,
                "client_id": credentials.client_id,
                "client_secret": credentials.client_secret,
                "grant_type": "refresh_token",
            },
        )
    if response.status_code >= 400:
        raise UpstreamError(
            "Could not refresh the Google token", details={"body": response.text[:400]}
        )

    payload = response.json()
    connection.access_token_encrypted = cipher.encrypt(payload["access_token"], aad=aad)
    connection.expires_at = datetime.now(UTC) + timedelta(seconds=int(payload.get("expires_in", 3600)))
    return payload["access_token"]


async def list_drive_files(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    folder_id: str | None = None,
    query: str | None = None,
    page_token: str | None = None,
) -> dict[str, Any]:
    token = await access_token(session, workspace_id)

    clauses = [
        "trashed = false",
        (
            "(mimeType contains 'image/' or mimeType contains 'video/' "
            "or mimeType = 'application/vnd.google-apps.folder')"
        ),
    ]
    if folder_id:
        clauses.append(f"'{folder_id}' in parents")
    if query:
        safe = query.replace("'", "")
        clauses.append(f"name contains '{safe}'")

    params = {
        "q": " and ".join(clauses),
        "fields": "nextPageToken, files(id, name, mimeType, size, thumbnailLink, modifiedTime)",
        "pageSize": "50",
        "orderBy": "folder,modifiedTime desc",
    }
    if page_token:
        params["pageToken"] = page_token

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(
            DRIVE_FILES, params=params, headers={"authorization": f"Bearer {token}"}
        )
    if response.status_code >= 400:
        raise UpstreamError("Drive listing failed", details={"body": response.text[:400]})
    return response.json()


async def import_drive_file(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    file_id: str,
    user_id: uuid.UUID | None,
    folder_id: uuid.UUID | None = None,
) -> Any:
    token = await access_token(session, workspace_id)

    async with httpx.AsyncClient(timeout=120, follow_redirects=True) as client:
        meta = await client.get(
            f"{DRIVE_FILES}/{file_id}",
            params={"fields": "id, name, mimeType, size"},
            headers={"authorization": f"Bearer {token}"},
        )
        if meta.status_code >= 400:
            raise UpstreamError("Could not read that Drive file", details={"body": meta.text[:400]})
        info = meta.json()

        content = await client.get(
            f"{DRIVE_FILES}/{file_id}",
            params={"alt": "media"},
            headers={"authorization": f"Bearer {token}"},
        )
        if content.status_code >= 400:
            raise UpstreamError("Could not download that Drive file")

    asset = await media_service.create_from_stream(
        session,
        workspace_id=workspace_id,
        filename=info.get("name", "drive-file"),
        stream=io.BytesIO(content.content),
        uploaded_by_id=user_id,
        folder_id=folder_id,
        source=MediaSource.DRIVE,
        drive_file_id=file_id,
    )
    logger.info("drive_import", file_id=file_id, asset_id=str(asset.id))
    return asset


async def read_sheet(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    spreadsheet_id: str,
    sheet_name: str,
    start_row: int = 1,
    end_row: int = 500,
) -> list[list[str]]:
    token = await access_token(session, workspace_id)
    range_ref = f"{sheet_name}!A{start_row}:Z{end_row}"

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(
            f"{SHEETS_VALUES}/{spreadsheet_id}/values/{range_ref}",
            headers={"authorization": f"Bearer {token}"},
        )
    if response.status_code >= 400:
        raise UpstreamError("Could not read that sheet", details={"body": response.text[:400]})
    return response.json().get("values", [])


def parse_rows(
    rows: list[list[str]],
    column_map: dict[str, int],
    account_by_platform: dict[str, uuid.UUID],
    default_timezone: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    parsed: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []

    def make_reader(source: list[str]):
        def cell(key: str) -> str:
            position = column_map.get(key)
            if position is None or position >= len(source):
                return ""
            return str(source[position]).strip()

        return cell

    for index, row in enumerate(rows):
        cell = make_reader(row)

        body = cell("body")
        if not body:
            rejected.append({"row": index, "reason": "The body column is empty"})
            continue

        date_text = cell("date")
        time_text = cell("time") or "09:00"
        scheduled_at = None
        if date_text:
            for pattern in ("%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M", "%m/%d/%Y %H:%M"):
                try:
                    scheduled_at = datetime.strptime(f"{date_text} {time_text}", pattern).replace(
                        tzinfo=UTC
                    )
                    break
                except ValueError:
                    continue
            if scheduled_at is None:
                rejected.append(
                    {"row": index, "reason": f"Could not read the date '{date_text} {time_text}'"}
                )
                continue

        selected: list[uuid.UUID] = []
        for platform, account_id in account_by_platform.items():
            flag = cell(f"platform_{platform}").lower()
            if flag in {"1", "y", "yes", "true", "x"}:
                selected.append(account_id)

        if not selected:
            rejected.append({"row": index, "reason": "No platform column was marked"})
            continue

        parsed.append(
            {
                "title": cell("title") or body[:60],
                "master_body": body,
                "timezone": cell("timezone") or default_timezone,
                "scheduled_at": scheduled_at,
                "media_url": cell("media_url"),
                "campaign": cell("campaign"),
                "account_ids": selected,
                "source_row": index,
            }
        )

    return parsed, rejected


def parse_csv(content: str) -> tuple[list[str], list[list[str]]]:
    reader = csv.reader(io.StringIO(content))
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not rows:
        raise ValidationError("The file has no usable rows")
    return rows[0], rows[1:]


def infer_column_map(header: list[str]) -> dict[str, int]:
    normalised = [cell.strip().lower().replace(" ", "_") for cell in header]
    mapping: dict[str, int] = {}
    for key in COLUMN_KEYS:
        if key in normalised:
            mapping[key] = normalised.index(key)
    for index, cell in enumerate(normalised):
        if cell in {"caption", "message", "text", "content"} and "body" not in mapping:
            mapping["body"] = index
        if cell in {"publish_date", "scheduled_date"} and "date" not in mapping:
            mapping["date"] = index
        if cell in {"publish_time", "scheduled_time"} and "time" not in mapping:
            mapping["time"] = index
        if cell.startswith("platform_") is False and cell in {
            "facebook",
            "instagram",
            "threads",
            "linkedin",
            "x",
            "youtube",
            "tiktok",
            "pinterest",
            "reddit",
        }:
            mapping[f"platform_{cell}"] = index
    return mapping


async def import_parsed(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    author_id: uuid.UUID,
    parsed: list[dict[str, Any]],
    source: str,
    source_ref: str | None = None,
) -> dict[str, Any]:
    created = 0
    failures: list[dict[str, Any]] = []

    for item in parsed:
        try:
            post = await post_service.create_post(
                session,
                workspace_id=workspace_id,
                author_id=author_id,
                title=item["title"],
                master_body=item["master_body"],
                timezone=item["timezone"],
                campaign_id=None,
                scheduled_at=item["scheduled_at"],
                targets=[
                    {"social_account_id": account_id, "media_ids": []}
                    for account_id in item["account_ids"]
                ],
                tags=[source],
            )
            post.source = source
            post.source_ref = source_ref
            created += 1
        except Exception as exc:
            failures.append({"row": item["source_row"], "reason": str(exc)[:200]})

    return {"created": created, "failed": failures}


async def sync_binding(session: AsyncSession, binding_id: uuid.UUID) -> dict[str, Any]:
    binding = await session.get(SheetBinding, binding_id)
    if binding is None:
        raise NotFoundError("Sheet binding not found")
    if not binding.is_enabled:
        return {"skipped": "binding disabled"}

    start = max(binding.header_row + 1, binding.last_row_synced + 1)
    rows = await read_sheet(
        session,
        workspace_id=binding.workspace_id,
        spreadsheet_id=binding.spreadsheet_id,
        sheet_name=binding.sheet_name,
        start_row=start,
        end_row=start + 200,
    )
    if not rows:
        binding.last_synced_at = datetime.now(UTC)
        return {"created": 0, "failed": [], "rows_read": 0}

    accounts = (
        await session.scalars(
            select(SocialAccount).where(
                SocialAccount.workspace_id == binding.workspace_id,
                SocialAccount.is_enabled.is_(True),
            )
        )
    ).all()
    account_by_platform = {account.platform.value: account.id for account in accounts}

    parsed, rejected = parse_rows(
        rows,
        {key: int(value) for key, value in (binding.column_map or {}).items()},
        account_by_platform,
        "UTC",
    )
    result = await import_parsed(
        session,
        workspace_id=binding.workspace_id,
        author_id=binding.workspace_id,
        parsed=parsed,
        source="sheet",
        source_ref=binding.spreadsheet_id,
    )

    binding.last_row_synced = start + len(rows) - 1
    binding.last_synced_at = datetime.now(UTC)
    binding.last_error = None if not rejected else f"{len(rejected)} rows skipped"
    if binding.mode is SheetSyncMode.IMPORT_ONCE:
        binding.is_enabled = False

    logger.info(
        "sheet_sync",
        binding=binding.name,
        rows=len(rows),
        created=result["created"],
        rejected=len(rejected),
    )
    return {**result, "rejected": rejected, "rows_read": len(rows)}


def _self_check() -> None:
    header = ["Date", "Time", "Body", "Instagram", "X", "media_url"]
    mapping = infer_column_map(header)
    assert mapping["date"] == 0
    assert mapping["body"] == 2
    assert mapping["platform_instagram"] == 3
    assert mapping["platform_x"] == 4
    assert mapping["media_url"] == 5

    alt = infer_column_map(["publish_date", "caption", "facebook"])
    assert alt["date"] == 0
    assert alt["body"] == 1
    assert alt["platform_facebook"] == 2

    accounts = {"instagram": uuid.uuid4(), "x": uuid.uuid4()}
    rows = [
        ["2026-09-01", "09:30", "First post", "yes", "", ""],
        ["2026-09-02", "", "Second post", "", "x", ""],
        ["", "", "", "yes", "", ""],
        ["not-a-date", "09:00", "Third post", "yes", "", ""],
        ["2026-09-03", "10:00", "Fourth post", "", "", ""],
    ]
    parsed, rejected = parse_rows(rows, mapping, accounts, "UTC")

    assert len(parsed) == 2
    assert parsed[0]["master_body"] == "First post"
    assert parsed[0]["scheduled_at"].hour == 9
    assert parsed[0]["scheduled_at"].minute == 30
    assert parsed[1]["scheduled_at"].hour == 9, "a missing time must default to 09:00"
    assert parsed[0]["account_ids"] == [accounts["instagram"]]
    assert parsed[1]["account_ids"] == [accounts["x"]]

    reasons = {item["row"]: item["reason"] for item in rejected}
    assert "empty" in reasons[2]
    assert "date" in reasons[3]
    assert "platform" in reasons[4]

    columns, data = parse_csv("date,body,instagram\n2026-09-01,Hello,yes\n\n2026-09-02,World,yes\n")
    assert columns == ["date", "body", "instagram"]
    assert len(data) == 2

    try:
        parse_csv("\n\n")
    except ValidationError:
        pass
    else:
        raise AssertionError("an empty csv must be rejected")

    print("google self-check passed")


if __name__ == "__main__":
    _self_check()
