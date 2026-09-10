"""Event-bus consumer registration (ADR-031 / ADR-032).

Called once by the FastAPI app factory and once by the Celery app so that events
emitted from a request handler *or* a background task are both recorded to
``activity_log`` and routed to ``notifications``. Registration is idempotent.
"""

from __future__ import annotations

from app.core.events import DomainEvent, EventBus
from app.core.events import bus as _default_bus

_registered = False


def register_consumers(bus: EventBus = _default_bus, *, force: bool = False) -> None:
    global _registered
    if _registered and not force:
        return

    from sqlalchemy.orm import Session

    from app.domains.analytics.activity import record_activity
    from app.domains.notifications.service import NotificationService

    def _notify(event: DomainEvent, session: Session) -> None:
        NotificationService(session).record(event)

    bus.subscribe("*", record_activity)
    bus.subscribe("*", _notify)
    _registered = True
