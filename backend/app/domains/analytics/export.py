"""CSV export of the core datasets (M10)."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterator
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domains.analytics.models import ActivityEntry
from app.domains.companies.models import Company
from app.domains.contacts.models import Contact
from app.domains.email.models import EmailEvent, EmailQueue
from app.domains.jobs.models import Job
from app.domains.notifications.models import Notification
from app.domains.outreach.models import OutreachMessage

DATASETS: tuple[str, ...] = (
    "companies",
    "contacts",
    "jobs",
    "outreach",
    "email_queue",
    "email_events",
    "notifications",
    "activity",
)


def _rows(session: Session, dataset: str) -> tuple[list[str], list[list[Any]]]:
    match dataset:
        case "companies":
            cols = [
                "id",
                "name",
                "domain",
                "status",
                "priority",
                "ai_domains",
                "has_internships",
                "discovery_score",
                "created_at",
            ]
            cq = select(Company).where(Company.deleted_at.is_(None)).order_by(Company.created_at)
            return cols, [
                [
                    c.id,
                    c.name,
                    c.domain,
                    c.status,
                    c.priority,
                    ";".join(c.ai_domains or []),
                    c.has_internships,
                    c.discovery_score,
                    c.created_at,
                ]
                for c in session.scalars(cq)
            ]
        case "contacts":
            cols = [
                "id",
                "company_id",
                "full_name",
                "role_category",
                "seniority",
                "email",
                "email_status",
                "review_status",
                "discovery_score",
                "created_at",
            ]
            ctq = select(Contact).where(Contact.deleted_at.is_(None)).order_by(Contact.created_at)
            return cols, [
                [
                    c.id,
                    c.company_id,
                    c.full_name,
                    c.role_category,
                    c.seniority,
                    c.email,
                    c.email_status,
                    c.review_status,
                    c.discovery_score,
                    c.created_at,
                ]
                for c in session.scalars(ctq)
            ]
        case "jobs":
            cols = [
                "id",
                "company_id",
                "title",
                "location",
                "is_internship",
                "is_early_career",
                "status",
                "url",
                "posted_at",
            ]
            return cols, [
                [
                    j.id,
                    j.company_id,
                    j.title,
                    j.location,
                    j.is_internship,
                    j.is_early_career,
                    j.status,
                    j.url,
                    j.posted_at,
                ]
                for j in session.scalars(select(Job).order_by(Job.created_at))
            ]
        case "outreach":
            cols = [
                "id",
                "company_id",
                "contact_id",
                "type",
                "channel",
                "status",
                "personalization_score",
                "needs_review",
                "model",
                "created_at",
            ]
            return cols, [
                [
                    m.id,
                    m.company_id,
                    m.contact_id,
                    m.type,
                    m.channel,
                    m.status,
                    m.personalization_score,
                    m.needs_review,
                    m.model,
                    m.created_at,
                ]
                for m in session.scalars(
                    select(OutreachMessage).order_by(OutreachMessage.created_at)
                )
            ]
        case "email_queue":
            cols = [
                "id",
                "company_id",
                "to_email",
                "mode",
                "status",
                "priority",
                "scheduled_for",
                "attempts",
                "sent_at",
                "last_error",
            ]
            return cols, [
                [
                    r.id,
                    r.company_id,
                    r.to_email,
                    r.mode,
                    r.status,
                    r.priority,
                    r.scheduled_for,
                    r.attempts,
                    r.sent_at,
                    r.last_error,
                ]
                for r in session.scalars(select(EmailQueue).order_by(EmailQueue.created_at))
            ]
        case "email_events":
            cols = ["id", "email_queue_id", "type", "occurred_at", "payload"]
            return cols, [
                [e.id, e.email_queue_id, e.type, e.occurred_at, e.payload]
                for e in session.scalars(select(EmailEvent).order_by(EmailEvent.occurred_at))
            ]
        case "notifications":
            cols = [
                "id",
                "event_type",
                "channel",
                "status",
                "attempts",
                "title",
                "sent_at",
                "last_error",
                "created_at",
            ]
            return cols, [
                [
                    n.id,
                    n.event_type,
                    n.channel,
                    n.status,
                    n.attempts,
                    n.title,
                    n.sent_at,
                    n.last_error,
                    n.created_at,
                ]
                for n in session.scalars(select(Notification).order_by(Notification.created_at))
            ]
        case "activity":
            cols = ["id", "type", "title", "summary", "entity_type", "entity_id", "occurred_at"]
            return cols, [
                [a.id, a.type, a.title, a.summary, a.entity_type, a.entity_id, a.occurred_at]
                for a in session.scalars(
                    select(ActivityEntry).order_by(ActivityEntry.occurred_at.desc()).limit(10000)
                )
            ]
    raise ValueError(f"unknown dataset {dataset!r}")


def stream_csv(session: Session, dataset: str) -> Iterator[str]:
    cols, rows = _rows(session, dataset)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(cols)
    yield buf.getvalue()
    for row in rows:
        buf.seek(0)
        buf.truncate(0)
        writer.writerow(["" if v is None else v for v in row])
        yield buf.getvalue()
