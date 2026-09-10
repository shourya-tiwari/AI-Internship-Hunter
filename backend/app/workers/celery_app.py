"""Celery application instance."""

from __future__ import annotations

from celery import Celery

from app.core.config import get_settings
from app.workers.beat import BEAT_SCHEDULE

_settings = get_settings()

celery_app = Celery(
    "aih",
    broker=_settings.redis_url,
    backend=_settings.redis_url,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_max_tasks_per_child=500,
    beat_schedule=BEAT_SCHEDULE,
)

# Events emitted from background tasks must also reach the notifications /
# activity-log consumers (ADR-031 / ADR-032).
from app.wiring import register_consumers  # noqa: E402

register_consumers()
