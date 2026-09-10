"""Enumerations for the email-delivery domain (DATABASE.md section 4)."""

from __future__ import annotations

from enum import StrEnum


class QueueStatus(StrEnum):
    WAITING_APPROVAL = "waiting_approval"  # reserved for bulk mode (M7)
    WAITING_COOLDOWN = "waiting_cooldown"
    SCHEDULED = "scheduled"
    SENDING = "sending"
    SENT = "sent"
    FAILED = "failed"
    CANCELLED = "cancelled"
    # driven by M8 (reply detection) - present so the enum is stable
    REPLIED = "replied"
    FOLLOWUP_DUE = "followup_due"
    CLOSED = "closed"


class SendMode(StrEnum):
    MANUAL = "manual"
    BULK = "bulk"  # M7


#: rows the dispatcher will pick up
DISPATCHABLE: frozenset[QueueStatus] = frozenset({QueueStatus.SCHEDULED})

#: a row in one of these states can still be cancelled by the operator
NON_TERMINAL: frozenset[QueueStatus] = frozenset(
    {
        QueueStatus.WAITING_APPROVAL,
        QueueStatus.WAITING_COOLDOWN,
        QueueStatus.SCHEDULED,
        QueueStatus.SENDING,
        QueueStatus.FAILED,
        QueueStatus.FOLLOWUP_DUE,
    }
)

TERMINAL: frozenset[QueueStatus] = frozenset(
    {QueueStatus.SENT, QueueStatus.CANCELLED, QueueStatus.CLOSED, QueueStatus.REPLIED}
)


class EventType(StrEnum):
    QUEUED = "queued"
    APPROVED = "approved"
    SCHEDULED = "scheduled"
    SENDING = "sending"
    SENT = "sent"
    SEND_FAILED = "send_failed"
    RETRY_SCHEDULED = "retry_scheduled"
    COOLDOWN_APPLIED = "cooldown_applied"
    CANCELLED = "cancelled"
    RESCHEDULED = "rescheduled"
    SUPPRESSED = "suppressed"
