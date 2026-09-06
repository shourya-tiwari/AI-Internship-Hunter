"""Celery Beat schedule.

M0 registers a single no-op heartbeat to prove the periodic loop works end to end.
Real infrastructure tasks are added from M6 (email dispatch) and M8 (Gmail watch).
"""

from __future__ import annotations

from typing import Any

BEAT_SCHEDULE: dict[str, dict[str, Any]] = {
    "heartbeat": {
        "task": "workers.heartbeat",
        "schedule": 300.0,  # seconds
    },
}
