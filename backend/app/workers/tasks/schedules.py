from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from croniter import croniter
from sqlalchemy import select

from app.core.log import get_logger
from app.db.session import session_scope
from app.models.automation import Schedule
from app.models.enums import ScheduleKind
from app.workers.celery_app import celery_app
from app.workers.runner import run_async

logger = get_logger("worker.schedules")


def next_run(cron_expression: str, timezone_name: str, after: datetime | None = None) -> datetime:
    zone = ZoneInfo(timezone_name)
    base = (after or datetime.now(UTC)).astimezone(zone)
    return croniter(cron_expression, base).get_next(datetime).astimezone(UTC)


async def _tick() -> dict[str, int]:
    fired = 0
    async with session_scope() as session:
        due = (
            await session.scalars(
                select(Schedule).where(
                    Schedule.is_enabled.is_(True),
                    Schedule.next_run_at.is_not(None),
                    Schedule.next_run_at <= datetime.now(UTC),
                )
            )
        ).all()

        for schedule in due:
            try:
                _dispatch(schedule)
                schedule.last_status = "dispatched"
                schedule.failure_count = 0
                fired += 1
            except Exception as exc:
                schedule.last_status = f"error: {type(exc).__name__}"
                schedule.failure_count += 1
                logger.warning(
                    "schedule_dispatch_failed", schedule=schedule.name, error=str(exc)
                )
            schedule.last_run_at = datetime.now(UTC)
            schedule.next_run_at = next_run(schedule.cron_expression, schedule.timezone)

    if fired:
        logger.info("schedule_tick", fired=fired)
    return {"fired": fired}


def _dispatch(schedule: Schedule) -> None:
    if schedule.kind is ScheduleKind.METRICS_POLL:
        celery_app.send_task("metrics.collect", queue="metrics")
    elif schedule.kind is ScheduleKind.SHEET_SYNC:
        celery_app.send_task(
            "sheets.sync_binding",
            args=[str(schedule.payload.get("binding_id"))],
            queue="default",
        )
    elif schedule.kind is ScheduleKind.AUTOMATION:
        celery_app.send_task(
            "automation.run_scheduled",
            args=[str(schedule.payload.get("automation_id"))],
            queue="inbox",
        )
    elif schedule.kind is ScheduleKind.RECURRING_POST:
        celery_app.send_task(
            "posts.create_recurring", args=[str(schedule.id)], queue="default"
        )


@celery_app.task(name="schedules.tick")
def tick() -> dict[str, int]:
    return run_async(_tick())
