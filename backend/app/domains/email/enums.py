"""Enumerations for the email-delivery domain (DATABASE.md section 4)."""

from __future__ import annotations

from enum import StrEnum


class QueueStatus(StrEnum):
    WAITING_APPROVAL = "waiting_approval"  # reserved for a future queue-level approval step
    WAITING_COOLDOWN = "waiting_cooldown"
    SCHEDULED = "scheduled"
    SENDING = "sending"
    SENT = "sent"
    FAILED = "failed"
    CANCELLED = "cancelled"
    REPLIED = "replied"  # a genuine inbound reply landed on this row's thread (M8)
    FOLLOWUP_DUE = "followup_due"
    CLOSED = "closed"  # max follow-ups reached with no reply (M8)


class SendMode(StrEnum):
    MANUAL = "manual"
    BULK = "bulk"


#: reasons a row sits in ``waiting_cooldown``
COOLDOWN_COMPANY = "company_cooldown"
COOLDOWN_SERIALIZE = "company_serialize"  # a sibling for the same company is still live
COOLDOWN_QUEUE_PAUSED = "queue_paused"
COOLDOWN_REPLY_PAUSE = "reply_pause"  # the company got a genuine reply (M8)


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
    # M7 / M8
    BOUNCED = "bounced"
    REPLIED = "replied"
    CLOSED = "closed"
    QUEUE_PAUSED_BY_REPLY = "queue_paused_by_reply"
    RESUMED = "resumed"
    FOLLOWUP_QUEUED = "followup_queued"
