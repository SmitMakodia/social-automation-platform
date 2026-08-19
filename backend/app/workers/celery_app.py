from __future__ import annotations

from celery import Celery
from celery.signals import setup_logging

from app.core.config import settings
from app.core.log import configure_logging

celery_app = Celery(
    "social_automation",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=[
        "app.workers.tasks.publishing",
        "app.workers.tasks.maintenance",
        "app.workers.tasks.metrics",
        "app.workers.tasks.inbox",
        "app.workers.tasks.schedules",
        "app.workers.tasks.sheets",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    task_track_started=True,
    worker_prefetch_multiplier=1,
    worker_max_tasks_per_child=500,
    result_expires=86400,
    broker_transport_options={"visibility_timeout": settings.scheduler_lease_timeout_seconds},
    task_default_queue="default",
    task_routes={
        "publish.*": {"queue": "publish"},
        "metrics.*": {"queue": "metrics"},
        "inbox.*": {"queue": "inbox"},
        "ai.*": {"queue": "ai"},
        "media.*": {"queue": "media"},
    },
)

celery_app.conf.beat_schedule = {
    "claim-due-posts": {
        "task": "publish.claim_due",
        "schedule": float(settings.scheduler_claim_interval_seconds),
        "options": {"queue": "publish", "expires": settings.scheduler_claim_interval_seconds * 2},
    },
    "collect-metrics": {
        "task": "metrics.collect",
        "schedule": float(settings.metrics_poll_interval_minutes * 60),
        "options": {"queue": "metrics"},
    },
    "refresh-rollups": {
        "task": "metrics.rollup",
        "schedule": float(settings.metrics_rollup_interval_minutes * 60),
        "options": {"queue": "metrics"},
    },
    "sync-inbox": {
        "task": "inbox.sync",
        "schedule": 300.0,
        "options": {"queue": "inbox"},
    },
    "refresh-tokens": {
        "task": "maintenance.refresh_tokens",
        "schedule": 1800.0,
        "options": {"queue": "default"},
    },
    "prune-sessions": {
        "task": "maintenance.prune_sessions",
        "schedule": 86400.0,
        "options": {"queue": "default"},
    },
    "sync-sheets": {
        "task": "sheets.sync_all",
        "schedule": 900.0,
        "options": {"queue": "default"},
    },
    "schedule-tick": {
        "task": "schedules.tick",
        "schedule": 60.0,
        "options": {"queue": "default"},
    },
}


@setup_logging.connect
def _configure_worker_logging(**_kwargs: object) -> None:
    configure_logging(settings.log_level, settings.log_json)
