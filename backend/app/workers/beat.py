"""Celery Beat schedule.

Beat owns only the safety-critical loop (ADR-007): draining ``email_queue`` and
keeping the Gmail token fresh so sending survives n8n downtime. M8 adds Gmail watch
renewal here.
"""

from __future__ import annotations

from typing import Any

from celery.schedules import crontab

BEAT_SCHEDULE: dict[str, dict[str, Any]] = {
    "heartbeat": {
        "task": "workers.heartbeat",
        "schedule": 300.0,  # seconds
    },
    "drain-email-queue": {
        "task": "workers.drain_email_queue",
        "schedule": 120.0,  # every 2 minutes
    },
    "refresh-gmail-token": {
        "task": "workers.refresh_gmail_token",
        "schedule": 1800.0,  # every 30 minutes
    },
    "deliver-notifications": {
        "task": "workers.deliver_notifications",
        "schedule": 60.0,  # every minute (M9) - retries with exponential backoff
    },
    # M11: nightly data-retention purge fallback. n8n `40-retention` is the primary
    # trigger; this keeps it running if n8n is down. 03:17 UTC to dodge the report cron.
    "retention-purge": {
        "task": "workers.run_retention_beat",
        "schedule": crontab(hour=3, minute=17),
    },
}
