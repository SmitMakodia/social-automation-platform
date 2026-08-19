from __future__ import annotations

import asyncio
import hashlib
import random
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select

from app.core.config import settings
from app.core.log import configure_logging, get_logger
from app.core.security import hash_password
from app.db.session import session_scope
from app.models.automation import Automation, AutomationRun
from app.models.connections import SocialAccount
from app.models.content import Approval, Campaign, Post, PostTarget, QueueSlot
from app.models.conversations import CannedReply, Conversation, Message
from app.models.enums import (
    AiKind,
    ApprovalAction,
    AutomationRunStatus,
    AutomationTrigger,
    ConversationKind,
    ConversationStatus,
    ErrorClass,
    MediaKind,
    MediaSource,
    MessageDirection,
    NotificationKind,
    Platform,
    PostStatus,
    SentBy,
    Sentiment,
    TargetStatus,
    WorkspaceRole,
)
from app.models.identity import User, Workspace, WorkspaceMember
from app.models.media import MediaAsset, MediaFolder, PostMedia
from app.models.operations import AiGeneration, ApiUsageLedger, Notification, RateLimitState
from app.models.telemetry import AccountMetricSnapshot, MetricSnapshot, PublishAttempt
from app.platforms import registry
from app.platforms.capabilities import manifest_for
from app.services import accounts as account_service
from app.services import auth as auth_service
from app.services import media as media_service
from app.services import metrics as metrics_service

logger = get_logger("seed")

DEMO_PASSWORD = "correct-horse-9-battery"
DEMO_DOMAIN = "acmecoffee.co"

TEAM = [
    ("owner", "Ada Owner", WorkspaceRole.OWNER),
    ("admin", "Alan Admin", WorkspaceRole.ADMIN),
    ("editor", "Elena Editor", WorkspaceRole.EDITOR),
    ("approver", "Amir Approver", WorkspaceRole.APPROVER),
    ("viewer", "Vera Viewer", WorkspaceRole.VIEWER),
]

CAMPAIGNS = [
    ("Spring Harvest Launch", "Single origin arrivals from Huila and Yirgacheffe"),
    ("Brew Guide Series", "Weekly technique explainers for home brewers"),
    ("Wholesale Partners", "Case studies from cafes serving our roasts"),
    ("Sustainability Report", "Where the beans come from and what we pay"),
]

BODIES = [
    "The Huila lot landed this morning. Stone fruit, cane sugar, and a finish that keeps going.",
    "Three variables decide your espresso: dose, yield, time. Fix two, move one, taste, repeat.",
    "Our wholesale partners now pour in fourteen cities. Here is what changed for one of them.",
    "Cold brew season starts now. Coarse grind, sixteen hours, filtered water, no shortcuts.",
    "A roast profile is a hypothesis. The cupping table is the experiment.",
    "New bags, same beans. Compostable liner, resealable, and finally the right size.",
    "Water is ninety eight percent of the cup. Most people fix the beans and ignore it.",
    "Behind the counter with our head roaster on why she still cups every batch by hand.",
    "We paid thirty percent above the C price this season. Here is the receipt and the reasoning.",
    "Grind finer than you think, then go one step finer. Report back.",
    "The Yirgacheffe is back in stock and it is the cleanest lot we have had in two years.",
    "Six months of dialling in a single machine, written up so you do not have to repeat it.",
    "Decaf is not a compromise when the green is this good. Sugarcane process, Colombia.",
    "Our cafe partners asked for a smaller bag. Two hundred grams, same roast date policy.",
    "Every batch gets a roast curve, a cupping score and a name. None of it is marketing.",
]

COMMENTS = [
    "Do you ship to Canada?",
    "What is the price on the Huila?",
    "This looks incredible, well done",
    "How long does delivery usually take?",
    "Is this available in store or online only?",
    "Not what I expected honestly, the last bag was stale",
    "Can you share the brew recipe you used here?",
    "Do you do wholesale for a small cafe?",
    "Any chance of a decaf version?",
    "Been buying from you for two years, never disappointed",
    "My order arrived damaged, who do I contact?",
    "What roast level is this?",
    "Do you have a subscription option?",
    "Would love to collaborate, I run a coffee channel",
    "Sold out again, please restock",
]

REPLIES = [
    "We ship to Canada, three to five working days.",
    "Sent you the current price list in a message.",
    "Thank you, that means a lot to the roasting team.",
    "Usually two working days within the country.",
    "Both, the online stock updates every morning.",
    "Sorry to hear that. A colleague will follow up with you directly.",
]

CANNED = [
    ("ship", "Shipping times", "We ship within two working days and send tracking as soon as it leaves."),
    ("price", "Price list", "Here is the current price list. Wholesale rates are on the second page."),
    ("stock", "Restock", "That one is back in stock next Tuesday. We can hold a bag for you."),
    ("wholesale", "Wholesale enquiry", "We work with cafes of any size. Tell us your weekly volume and we will quote."),
]

NAMES = ["Sam Ortega", "Priya Nair", "Tom Becker", "Lena Hart", "Yusuf Aydin", "Marta Ruiz"]

FAILURE_CASES = [
    (ErrorClass.RATE_LIMITED, "Rate limit reached, retry after 900 seconds", 429),
    (ErrorClass.AUTH_EXPIRED, "The access token has expired", 401),
    (ErrorClass.VALIDATION_FAILED, "Caption exceeds the platform character limit", 400),
    (ErrorClass.TRANSIENT, "Upstream returned 503 Service Unavailable", 503),
    (ErrorClass.MEDIA_PROCESSING, "Media container still processing after timeout", 408),
]

PRICE_FLOW = {
    "nodes": [
        {"id": "trigger", "type": "trigger", "kind": "comment_created", "position": {"x": 40, "y": 140}},
        {
            "id": "keyword",
            "type": "condition",
            "kind": "keyword",
            "config": {"keywords": ["price", "cost", "how much"]},
            "position": {"x": 300, "y": 140},
        },
        {"id": "window", "type": "condition", "kind": "dm_window_open", "config": {}, "position": {"x": 560, "y": 60}},
        {
            "id": "send",
            "type": "action",
            "kind": "private_reply",
            "config": {"body": "Just sent you the price list in a message."},
            "position": {"x": 820, "y": 20},
        },
        {"id": "assign", "type": "action", "kind": "assign_human", "config": {}, "position": {"x": 820, "y": 170}},
        {"id": "end", "type": "flow", "kind": "end", "position": {"x": 1080, "y": 100}},
    ],
    "edges": [
        {"from": "trigger", "to": "keyword", "label": "next"},
        {"from": "keyword", "to": "window", "label": "yes"},
        {"from": "keyword", "to": "end", "label": "no"},
        {"from": "window", "to": "send", "label": "yes"},
        {"from": "window", "to": "assign", "label": "no"},
        {"from": "send", "to": "end", "label": "next"},
        {"from": "assign", "to": "end", "label": "next"},
    ],
}

COMPLAINT_FLOW = {
    "nodes": [
        {"id": "trigger", "type": "trigger", "kind": "comment_created", "position": {"x": 40, "y": 120}},
        {
            "id": "sentiment",
            "type": "condition",
            "kind": "sentiment",
            "config": {"values": ["negative"]},
            "position": {"x": 300, "y": 120},
        },
        {"id": "assign", "type": "action", "kind": "assign_human", "config": {}, "position": {"x": 560, "y": 60}},
        {
            "id": "tag",
            "type": "action",
            "kind": "add_tag",
            "config": {"tag": "needs-care"},
            "position": {"x": 820, "y": 60},
        },
        {"id": "end", "type": "flow", "kind": "end", "position": {"x": 1080, "y": 120}},
    ],
    "edges": [
        {"from": "trigger", "to": "sentiment", "label": "next"},
        {"from": "sentiment", "to": "assign", "label": "yes"},
        {"from": "sentiment", "to": "end", "label": "no"},
        {"from": "assign", "to": "tag", "label": "next"},
        {"from": "tag", "to": "end", "label": "next"},
    ],
}

PALETTE = [(23, 96, 58), (208, 95, 40), (47, 111, 176), (201, 143, 10), (212, 119, 155), (91, 70, 184)]
SHAPES = [(1080, 1080, "square"), (1080, 1350, "portrait"), (1200, 628, "landscape"), (1080, 1920, "story")]


def _make_image(width: int, height: int, index: int) -> bytes:
    from io import BytesIO

    from PIL import Image, ImageDraw

    base = PALETTE[index % len(PALETTE)]
    image = Image.new("RGB", (width, height), base)
    draw = ImageDraw.Draw(image)
    limit = min(width, height) // 2 - 8
    for step in range(6):
        inset = min(limit, step * min(width, height) // 14)
        if inset < 0 or width - inset <= inset or height - inset <= inset:
            break
        shade = tuple(min(255, channel + step * 18) for channel in base)
        draw.ellipse(
            [inset, inset, width - inset, height - inset],
            outline=shade,
            width=max(2, min(width, height) // 90),
        )
    draw.rectangle([0, height - height // 6, width, height], fill=tuple(max(0, c - 30) for c in base))
    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=88)
    return buffer.getvalue()


async def _ensure_user(session, email: str, name: str) -> User:
    existing = await session.scalar(select(User).where(User.email == email))
    if existing is not None:
        return existing
    user = User(email=email, full_name=name, password_hash=hash_password(DEMO_PASSWORD))
    session.add(user)
    await session.flush()
    return user


async def _wipe(session, workspace_id: uuid.UUID) -> None:
    post_ids = (await session.scalars(select(Post.id).where(Post.workspace_id == workspace_id))).all()
    target_ids = (
        await session.scalars(select(PostTarget.id).where(PostTarget.workspace_id == workspace_id))
    ).all()
    account_ids = (
        await session.scalars(select(SocialAccount.id).where(SocialAccount.workspace_id == workspace_id))
    ).all()

    if target_ids:
        await session.execute(delete(MetricSnapshot).where(MetricSnapshot.post_target_id.in_(target_ids)))
        await session.execute(delete(PublishAttempt).where(PublishAttempt.post_target_id.in_(target_ids)))
        await session.execute(delete(PostMedia).where(PostMedia.post_target_id.in_(target_ids)))
    if account_ids:
        await session.execute(
            delete(AccountMetricSnapshot).where(AccountMetricSnapshot.social_account_id.in_(account_ids))
        )
        await session.execute(delete(RateLimitState).where(RateLimitState.social_account_id.in_(account_ids)))

    await session.execute(delete(Message).where(Message.workspace_id == workspace_id))
    await session.execute(delete(Conversation).where(Conversation.workspace_id == workspace_id))
    await session.execute(delete(AutomationRun).where(AutomationRun.workspace_id == workspace_id))
    await session.execute(delete(Automation).where(Automation.workspace_id == workspace_id))
    if post_ids:
        await session.execute(delete(Approval).where(Approval.post_id.in_(post_ids)))
    await session.execute(delete(PostTarget).where(PostTarget.workspace_id == workspace_id))
    await session.execute(delete(Post).where(Post.workspace_id == workspace_id))
    await session.execute(delete(Notification).where(Notification.workspace_id == workspace_id))
    await session.execute(delete(AiGeneration).where(AiGeneration.workspace_id == workspace_id))
    await session.execute(delete(ApiUsageLedger).where(ApiUsageLedger.workspace_id == workspace_id))
    await session.execute(delete(CannedReply).where(CannedReply.workspace_id == workspace_id))
    await session.execute(delete(QueueSlot).where(QueueSlot.workspace_id == workspace_id))
    await session.flush()


async def seed(reset: bool = True) -> dict[str, object]:
    rng = random.Random(20260812)
    now = datetime.now(UTC)
    billing = now.strftime("%Y-%m")

    async with session_scope() as session:
        workspace = await session.scalar(select(Workspace).where(Workspace.slug == "acme-coffee"))
        if workspace is None:
            workspace = Workspace(
                name="Acme Coffee Roasters",
                slug="acme-coffee",
                timezone="Europe/Madrid",
                approval_required=True,
                brand_voice=(
                    "Warm, precise, never hyped. Short sentences. Specific over clever. "
                    "No exclamation marks."
                ),
            )
            session.add(workspace)
            await session.flush()

        if reset:
            await _wipe(session, workspace.id)

        members: dict[WorkspaceRole, User] = {}
        for handle, name, role in TEAM:
            user = await _ensure_user(session, f"{handle}@{DEMO_DOMAIN}", name)
            members[role] = user
            if await auth_service.membership_for(session, user_id=user.id, workspace_id=workspace.id) is None:
                session.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role=role))
        await session.flush()

        owner = members[WorkspaceRole.OWNER]
        editor = members[WorkspaceRole.EDITOR]
        approver = members[WorkspaceRole.APPROVER]

        campaigns: list[Campaign] = []
        for index, (name, description) in enumerate(CAMPAIGNS):
            campaign = await session.scalar(
                select(Campaign).where(Campaign.workspace_id == workspace.id, Campaign.name == name)
            )
            if campaign is None:
                campaign = Campaign(
                    workspace_id=workspace.id,
                    name=name,
                    description=description,
                    color_slot=index + 1,
                    starts_at=now - timedelta(days=60),
                    ends_at=now + timedelta(days=30),
                )
                session.add(campaign)
            campaigns.append(campaign)
        await session.flush()

        folder = await session.scalar(
            select(MediaFolder).where(MediaFolder.workspace_id == workspace.id, MediaFolder.name == "Brand")
        )
        if folder is None:
            folder = MediaFolder(workspace_id=workspace.id, name="Brand")
            session.add(folder)
            await session.flush()

        settings.media_storage_root.mkdir(parents=True, exist_ok=True)
        assets: list[MediaAsset] = []

        for index in range(10):
            width, height, shape = SHAPES[index % len(SHAPES)]
            payload = _make_image(width, height, index)
            checksum = hashlib.sha256(payload).hexdigest()

            asset = await session.scalar(
                select(MediaAsset).where(
                    MediaAsset.workspace_id == workspace.id,
                    MediaAsset.checksum_sha256 == checksum,
                )
            )
            if asset is None:
                storage_key = f"{workspace.id}/{checksum[:2]}/{checksum}"
                path = media_service.storage_path(storage_key)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(payload)

                asset = MediaAsset(
                    workspace_id=workspace.id,
                    folder_id=folder.id,
                    source=MediaSource.UPLOAD,
                    kind=MediaKind.IMAGE,
                    filename=f"{shape}-{index + 1}.jpg",
                    storage_key=storage_key,
                    mime_type="image/jpeg",
                    byte_size=len(payload),
                    checksum_sha256=checksum,
                    width=width,
                    height=height,
                    aspect_ratio=round(width / height, 4),
                    alt_text=f"Abstract {shape} brand image in the house palette",
                    tags=["brand", shape],
                    uploaded_by_id=editor.id,
                    probe_json={"width": width, "height": height, "format": "JPEG"},
                )
                session.add(asset)
            url, expires = media_service.public_url_for(asset.storage_key)
            asset.public_url = url
            asset.public_url_expires_at = expires
            assets.append(asset)

        for index in range(3):
            checksum = hashlib.sha256(f"seed-video-{index}".encode()).hexdigest()
            asset = await session.scalar(
                select(MediaAsset).where(
                    MediaAsset.workspace_id == workspace.id,
                    MediaAsset.checksum_sha256 == checksum,
                )
            )
            if asset is None:
                asset = MediaAsset(
                    workspace_id=workspace.id,
                    folder_id=folder.id,
                    source=MediaSource.UPLOAD,
                    kind=MediaKind.VIDEO,
                    filename=f"clip-{index + 1}.mp4",
                    storage_key=f"{workspace.id}/video/{checksum}",
                    mime_type="video/mp4",
                    byte_size=rng.randrange(8_000_000, 60_000_000),
                    checksum_sha256=checksum,
                    width=1080,
                    height=1920,
                    duration_ms=rng.randrange(12_000, 55_000),
                    aspect_ratio=0.5625,
                    video_codec="h264",
                    frame_rate=30.0,
                    alt_text="Vertical brand clip",
                    tags=["brand", "video"],
                    uploaded_by_id=editor.id,
                )
                session.add(asset)
            assets.append(asset)
        await session.flush()

        images = [a for a in assets if a.kind is MediaKind.IMAGE]
        videos = [a for a in assets if a.kind is MediaKind.VIDEO]

        connected: list[SocialAccount] = []
        for platform in Platform:
            existing = await session.scalar(
                select(SocialAccount).where(
                    SocialAccount.workspace_id == workspace.id,
                    SocialAccount.platform == platform,
                )
            )
            if existing is not None:
                connected.append(existing)
                continue
            if not registry.uses_mock(platform):
                continue
            connected.append(
                await account_service.connect_mock(
                    session,
                    platform=platform,
                    workspace_id=workspace.id,
                    user_id=owner.id,
                    seed=f"seed-{platform.value}",
                )
            )
        await session.flush()

        for account in connected:
            for weekday in range(5):
                for minute in (9 * 60, 13 * 60 + 30, 18 * 60):
                    session.add(
                        QueueSlot(
                            workspace_id=workspace.id,
                            social_account_id=account.id,
                            weekday=weekday,
                            minute_of_day=minute,
                        )
                    )

        for shortcut, title, body in CANNED:
            session.add(
                CannedReply(
                    workspace_id=workspace.id,
                    shortcut=shortcut,
                    title=title,
                    body=body,
                    usage_count=rng.randrange(2, 40),
                )
            )

        posts_created = 0
        snapshots = 0
        attempts = 0

        for day_offset in range(75, -15, -1):
            for _ in range(rng.choice([0, 1, 1, 1, 2, 2, 3])):
                when = now - timedelta(
                    days=day_offset,
                    hours=rng.choice([-9, -7, -5, -3, 1, 3, 5]),
                    minutes=rng.choice([0, 15, 30, 45]),
                )
                is_future = when > now
                body = rng.choice(BODIES)
                campaign = rng.choice(campaigns)
                roll = rng.random()

                if is_future:
                    status = (
                        PostStatus.SCHEDULED
                        if roll < 0.6
                        else PostStatus.IN_REVIEW
                        if roll < 0.75
                        else PostStatus.APPROVED
                        if roll < 0.9
                        else PostStatus.DRAFT
                    )
                else:
                    status = (
                        PostStatus.PUBLISHED
                        if roll < 0.84
                        else PostStatus.PARTIALLY_FAILED
                        if roll < 0.93
                        else PostStatus.FAILED
                    )

                pending_review = status in {PostStatus.DRAFT, PostStatus.IN_REVIEW}
                post = Post(
                    workspace_id=workspace.id,
                    campaign_id=campaign.id,
                    title=body[:60],
                    master_body=body,
                    status=status,
                    timezone=workspace.timezone,
                    scheduled_at=when,
                    published_at=None if is_future else when,
                    created_by_id=editor.id,
                    approved_by_id=None if pending_review else approver.id,
                    approved_at=None if pending_review else when - timedelta(hours=3),
                    tags=rng.sample(["seed", "organic", "launch", "evergreen"], k=2),
                    version=rng.randrange(1, 4),
                )
                session.add(post)
                await session.flush()
                posts_created += 1

                session.add(
                    Approval(
                        post_id=post.id,
                        actor_id=editor.id,
                        action=ApprovalAction.SUBMITTED,
                        comment="Ready for review",
                        post_version=1,
                    )
                )
                if not pending_review:
                    session.add(
                        Approval(
                            post_id=post.id,
                            actor_id=approver.id,
                            action=ApprovalAction.APPROVED,
                            comment=rng.choice(["Looks good", "Approved", "Fine to publish"]),
                            post_version=1,
                        )
                    )

                chosen = rng.sample(connected, k=min(len(connected), rng.randrange(2, 6)))
                degraded = status in {PostStatus.PARTIALLY_FAILED, PostStatus.FAILED}

                for position, account in enumerate(chosen):
                    manifest = manifest_for(account.platform)
                    pool = videos if account.platform in {Platform.YOUTUBE, Platform.TIKTOK} else images

                    if is_future:
                        target_status = (
                            TargetStatus.SCHEDULED
                            if status in {PostStatus.SCHEDULED, PostStatus.APPROVED}
                            else TargetStatus.DRAFT
                        )
                    elif status is PostStatus.FAILED or (degraded and position == 0):
                        target_status = TargetStatus.FAILED
                    else:
                        target_status = TargetStatus.PUBLISHED

                    published = target_status is TargetStatus.PUBLISHED
                    error = rng.choice(FAILURE_CASES) if target_status is TargetStatus.FAILED else None

                    target = PostTarget(
                        post_id=post.id,
                        workspace_id=workspace.id,
                        social_account_id=account.id,
                        platform=account.platform,
                        body=body[: manifest.text.max_chars or len(body)],
                        variant=manifest.variant_or_default(None),
                        idempotency_key=uuid.uuid4(),
                        status=target_status,
                        scheduled_at=when,
                        published_at=when if published else None,
                        external_post_id=(
                            f"seed_{account.platform.value}_{uuid.uuid4().hex[:16]}" if published else None
                        ),
                        permalink=(
                            f"https://example.invalid/{account.platform.value}/p/{uuid.uuid4().hex[:10]}"
                            if published
                            else None
                        ),
                        attempt_count=1 if published else (rng.randrange(2, 6) if error else 0),
                        last_error_class=error[0] if error else None,
                        last_error_message=error[1] if error else None,
                    )
                    session.add(target)
                    await session.flush()

                    if manifest.media.required or rng.random() < 0.8:
                        count = rng.randrange(2, 4) if manifest.media.carousel_max >= 3 and rng.random() < 0.25 else 1
                        for order, asset in enumerate(rng.sample(pool, k=min(count, len(pool)))):
                            session.add(
                                PostMedia(post_target_id=target.id, media_asset_id=asset.id, position=order)
                            )
                            asset.usage_count += 1

                    if published:
                        session.add(
                            PublishAttempt(
                                post_target_id=target.id,
                                workspace_id=workspace.id,
                                platform=account.platform,
                                attempt_no=1,
                                step="publish",
                                succeeded=True,
                                http_status=200,
                                latency_ms=rng.randrange(320, 4200),
                                created_at=when,
                                request_snapshot={"body_length": len(target.body)},
                                response_snapshot={"external_post_id": target.external_post_id},
                            )
                        )
                        attempts += 1

                        cost = 0.0
                        units = 1
                        if account.platform is Platform.X:
                            cost = 0.20 if "http" in target.body else 0.015
                        if account.platform is Platform.YOUTUBE:
                            units = 100
                        session.add(
                            ApiUsageLedger(
                                workspace_id=workspace.id,
                                social_account_id=account.id,
                                platform=account.platform,
                                operation="publish",
                                units=units,
                                monetary_cost_usd=cost,
                                billing_period=billing,
                                occurred_at=when,
                                metadata_json={"target_id": str(target.id)},
                            )
                        )

                        ceiling = rng.randrange(1200, 42000)
                        for hour in (1, 6, 24, 72, 168):
                            captured = when + timedelta(hours=hour)
                            if captured > now:
                                break
                            factor = {1: 0.18, 6: 0.48, 24: 0.79, 72: 0.94, 168: 1.0}[hour]
                            reach = int(ceiling * factor)
                            rate = rng.uniform(0.012, 0.09)
                            engaged = int(reach * rate)
                            is_video = account.platform in {Platform.YOUTUBE, Platform.TIKTOK}
                            session.add(
                                MetricSnapshot(
                                    post_target_id=target.id,
                                    workspace_id=workspace.id,
                                    social_account_id=account.id,
                                    platform=account.platform,
                                    captured_at=captured,
                                    impressions=int(reach * rng.uniform(1.2, 1.9)),
                                    reach=reach,
                                    likes=int(engaged * 0.66),
                                    comments=int(engaged * 0.15),
                                    shares=int(engaged * 0.11),
                                    saves=int(engaged * 0.08),
                                    clicks=int(reach * rng.uniform(0.003, 0.025)),
                                    video_views=int(reach * rng.uniform(0.45, 0.92)) if is_video else 0,
                                    watch_time_ms=rng.randrange(4000, 60000) if is_video else 0,
                                    engagement_rate=round(rate, 6),
                                    hours_since_publish=hour,
                                    raw={"seed": True},
                                )
                            )
                            snapshots += 1

                    elif error:
                        for attempt_no in range(1, target.attempt_count + 1):
                            session.add(
                                PublishAttempt(
                                    post_target_id=target.id,
                                    workspace_id=workspace.id,
                                    platform=account.platform,
                                    attempt_no=attempt_no,
                                    step="publish",
                                    succeeded=False,
                                    http_status=error[2],
                                    error_class=error[0],
                                    error_code=error[0].value,
                                    error_message=error[1],
                                    latency_ms=rng.randrange(200, 3000),
                                    retry_after_seconds=900 if error[0] is ErrorClass.RATE_LIMITED else None,
                                    created_at=when + timedelta(minutes=attempt_no * 5),
                                    request_snapshot={"body_length": len(target.body)},
                                    response_snapshot={"error": error[1]},
                                )
                            )
                            attempts += 1

        for account in connected:
            base = rng.randrange(5200, 96000)
            for day_offset in range(75, -1, -1):
                base += rng.randrange(-25, 210)
                session.add(
                    AccountMetricSnapshot(
                        social_account_id=account.id,
                        workspace_id=workspace.id,
                        platform=account.platform,
                        captured_at=now - timedelta(days=day_offset),
                        followers=max(0, base),
                        following=rng.randrange(90, 1400),
                        profile_views=rng.randrange(140, 6200),
                        impressions=rng.randrange(4000, 240000),
                        reach=rng.randrange(3000, 190000),
                        raw={"seed": True},
                    )
                )

        automations: list[Automation] = []
        for name, description, trigger, graph, platforms, enabled, dry in (
            (
                "Price question to private reply",
                "When a comment mentions price, send the price list privately if the window is open, otherwise hand it to a person.",
                AutomationTrigger.COMMENT_CREATED,
                PRICE_FLOW,
                ["instagram", "facebook"],
                True,
                False,
            ),
            (
                "Negative sentiment to a human",
                "Anything that reads as a complaint is assigned and tagged so nobody automates an apology.",
                AutomationTrigger.COMMENT_CREATED,
                COMPLAINT_FLOW,
                ["instagram", "facebook", "x", "reddit"],
                True,
                False,
            ),
            (
                "New follower welcome",
                "Still in dry run while we agree the wording.",
                AutomationTrigger.FOLLOWER_GAINED,
                PRICE_FLOW,
                ["instagram"],
                False,
                True,
            ),
        ):
            automation = Automation(
                workspace_id=workspace.id,
                name=name,
                description=description,
                trigger=trigger,
                platforms=platforms,
                graph=graph,
                is_enabled=enabled,
                dry_run=dry,
                created_by_id=owner.id,
                run_count=rng.randrange(12, 260),
                last_run_at=now - timedelta(hours=rng.randrange(1, 40)),
            )
            session.add(automation)
            automations.append(automation)
        await session.flush()

        conversations_created = 0
        messages_created = 0

        for account in connected:
            manifest = manifest_for(account.platform)
            if not (manifest.conversations.comments or manifest.conversations.dm):
                continue

            for _ in range(rng.randrange(3, 9)):
                kind = ConversationKind.COMMENT
                if manifest.conversations.dm and rng.random() < 0.4:
                    kind = ConversationKind.DM

                opened = now - timedelta(hours=rng.randrange(1, 120))
                comment = rng.choice(COMMENTS)
                negative = any(word in comment for word in ("damaged", "stale", "Sold out"))
                positive = any(word in comment for word in ("incredible", "never disappointed"))
                sentiment = (
                    Sentiment.NEGATIVE if negative else Sentiment.POSITIVE if positive else Sentiment.NEUTRAL
                )
                intent = (
                    "question_price"
                    if "price" in comment
                    else "question_shipping"
                    if "ship" in comment or "delivery" in comment
                    else "complaint"
                    if negative
                    else "question_general"
                )
                window_hours = manifest.conversations.dm_window_hours
                status = ConversationStatus.OPEN if rng.random() < 0.55 else ConversationStatus.CLOSED

                conversation = Conversation(
                    workspace_id=workspace.id,
                    social_account_id=account.id,
                    platform=account.platform,
                    kind=kind,
                    external_thread_id=f"seed_{account.platform.value}_{uuid.uuid4().hex[:12]}",
                    participant_external_id=f"user_{uuid.uuid4().hex[:10]}",
                    participant_handle=f"visitor_{rng.randrange(1000, 9999)}",
                    participant_name=rng.choice(NAMES),
                    status=status,
                    sentiment=sentiment,
                    intent=intent,
                    tags=["needs-care"] if negative else [],
                    assigned_to_id=owner.id if negative else None,
                    window_expires_at=opened + timedelta(hours=window_hours) if window_hours else None,
                    last_inbound_at=opened,
                    last_message_at=opened,
                    unread_count=1 if status is ConversationStatus.OPEN else 0,
                    created_at=opened,
                )
                session.add(conversation)
                await session.flush()
                conversations_created += 1

                session.add(
                    Message(
                        conversation_id=conversation.id,
                        workspace_id=workspace.id,
                        external_id=f"msg_{uuid.uuid4().hex[:12]}",
                        direction=MessageDirection.INBOUND,
                        sent_by=SentBy.CONTACT,
                        body=comment,
                        sent_at=opened,
                    )
                )
                messages_created += 1

                if rng.random() < 0.65:
                    replied_at = opened + timedelta(minutes=rng.randrange(4, 220))
                    automated = rng.random() < 0.45
                    session.add(
                        Message(
                            conversation_id=conversation.id,
                            workspace_id=workspace.id,
                            external_id=f"msg_{uuid.uuid4().hex[:12]}",
                            direction=MessageDirection.OUTBOUND,
                            sent_by=SentBy.AUTOMATION if automated else SentBy.HUMAN,
                            author_id=None if automated else owner.id,
                            body=rng.choice(REPLIES),
                            sent_at=replied_at,
                        )
                    )
                    messages_created += 1
                    conversation.last_message_at = replied_at
                    conversation.first_response_seconds = int((replied_at - opened).total_seconds())
                    if automated:
                        conversation.automated_message_count = 1
                        conversation.unread_count = 0

                if kind is ConversationKind.DM and window_hours and rng.random() < 0.3:
                    conversation.window_expires_at = now - timedelta(hours=2)
                    session.add(
                        Message(
                            conversation_id=conversation.id,
                            workspace_id=workspace.id,
                            direction=MessageDirection.OUTBOUND,
                            sent_by=SentBy.AI,
                            body="Happy to help with that, a colleague will confirm the details.",
                            sent_at=now - timedelta(minutes=30),
                            is_draft=True,
                            draft_reason=(
                                f"The {window_hours} hour messaging window has closed. "
                                f"{manifest.label} requires a human to send outside it."
                            ),
                            delivery_status="draft",
                        )
                    )
                    messages_created += 1

        runs_created = 0
        for automation in automations:
            for _ in range(rng.randrange(6, 22)):
                started = now - timedelta(hours=rng.randrange(1, 300))
                outcome = rng.random()
                status = (
                    AutomationRunStatus.COMPLETED
                    if outcome < 0.72
                    else AutomationRunStatus.SKIPPED
                    if outcome < 0.92
                    else AutomationRunStatus.FAILED
                )
                matched = rng.random() < 0.6
                trace: list[dict] = [
                    {"node_id": "trigger", "node_type": "trigger", "outcome": "fired", "detail": {}},
                    {
                        "node_id": "keyword",
                        "node_type": "keyword",
                        "outcome": "yes" if matched else "no",
                        "detail": {"matched": matched, "keywords": ["price", "cost"]},
                    },
                ]
                if matched:
                    window_open = rng.random() < 0.7
                    trace.append(
                        {
                            "node_id": "window",
                            "node_type": "dm_window_open",
                            "outcome": "yes" if window_open else "no",
                            "detail": {"window_open": window_open},
                        }
                    )
                    trace.append(
                        {
                            "node_id": "send" if window_open else "assign",
                            "node_type": "private_reply" if window_open else "assign_human",
                            "outcome": "next",
                            "detail": (
                                {"sent": True, "mode": "private_reply"}
                                if window_open
                                else {
                                    "converted_to_draft": True,
                                    "compliance": "human_required_outside_window",
                                }
                            ),
                        }
                    )
                trace.append({"node_id": "end", "node_type": "end", "outcome": "stop", "detail": {}})

                session.add(
                    AutomationRun(
                        automation_id=automation.id,
                        workspace_id=workspace.id,
                        automation_version=1,
                        contact_external_id=f"user_{uuid.uuid4().hex[:10]}",
                        status=status,
                        was_dry_run=automation.dry_run,
                        trigger_payload={
                            "body": rng.choice(COMMENTS),
                            "platform": automation.platforms[0],
                        },
                        node_trace=trace,
                        halt_reason=(
                            "Cooldown active for this contact"
                            if status is AutomationRunStatus.SKIPPED
                            else None
                        ),
                        started_at=started,
                        finished_at=started + timedelta(milliseconds=rng.randrange(80, 900)),
                        duration_ms=rng.randrange(80, 900),
                        created_at=started,
                    )
                )
                runs_created += 1

        for kind, title, body, severity in (
            (NotificationKind.PUBLISH_FAILED, "Instagram publish failed", "The access token has expired", "critical"),
            (NotificationKind.ACCOUNT_DEGRADED, "Reconnect the X account", "Token refresh failed three times", "critical"),
            (NotificationKind.APPROVAL_REQUESTED, "Two posts are waiting for review", "Submitted by Elena Editor", "info"),
            (NotificationKind.QUOTA_WARNING, "Instagram daily quota is 80 percent used", "20 of 25 publishes remaining", "warning"),
            (NotificationKind.BUDGET_WARNING, "X spend is at 62 percent of budget", "Link posts cost thirteen times a plain one", "warning"),
        ):
            session.add(
                Notification(
                    workspace_id=workspace.id,
                    kind=kind,
                    title=title,
                    body=body,
                    severity=severity,
                    created_at=now - timedelta(hours=rng.randrange(1, 48)),
                )
            )

        for kind in (AiKind.CAPTION, AiKind.REWRITE, AiKind.HASHTAGS, AiKind.REPLY_DRAFT, AiKind.CLASSIFY):
            for _ in range(rng.randrange(3, 12)):
                input_tokens = rng.randrange(180, 1400)
                output_tokens = rng.randrange(60, 700)
                session.add(
                    AiGeneration(
                        workspace_id=workspace.id,
                        user_id=editor.id,
                        kind=kind,
                        provider="gemini",
                        model="gemini-2.5-flash",
                        prompt_hash=uuid.uuid4().hex,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        cost_usd=round((input_tokens + output_tokens) * 0.0000004, 6),
                        latency_ms=rng.randrange(400, 3600),
                        was_cached=rng.random() < 0.25,
                        billing_period=billing,
                        output={"seed": True},
                        created_at=now - timedelta(hours=rng.randrange(1, 400)),
                    )
                )

        await session.flush()
        rollups = await metrics_service.refresh_rollups(session, workspace_id=workspace.id, days=120)

        stats = {
            "workspace": workspace.slug,
            "accounts": len(connected),
            "campaigns": len(campaigns),
            "media_assets": len(assets),
            "posts": posts_created,
            "metric_snapshots": snapshots,
            "publish_attempts": attempts,
            "daily_rollups": rollups,
            "conversations": conversations_created,
            "messages": messages_created,
            "automations": len(automations),
            "automation_runs": runs_created,
        }

    logger.info("seed_complete", **stats)
    return stats


def main() -> None:
    configure_logging("INFO", False)
    result = asyncio.run(seed())
    print("\nSeed complete")
    for key, value in result.items():
        print(f"  {key}: {value}")
    print("\nSign in at http://localhost:3000 with any of:")
    for handle, _name, role in TEAM:
        print(f"  {handle}@{DEMO_DOMAIN}  ({role.value})")
    print(f"\nPassword for all demo users: {DEMO_PASSWORD}")


if __name__ == "__main__":
    main()
