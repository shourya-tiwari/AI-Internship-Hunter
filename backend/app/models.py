"""Import-all module so Alembic and tooling see every ORM model.

Import this (not the individual model modules) wherever the full metadata is needed.
"""

from __future__ import annotations

from app.core.db import Base
from app.domains.ai.models import LlmCall
from app.domains.analytics.models import ActivityEntry, Report
from app.domains.companies.models import Company, CompanySource
from app.domains.contacts.models import Contact
from app.domains.email.models import EmailEvent, EmailQueue, GmailSyncState, OAuthToken
from app.domains.jobs.models import Job
from app.domains.notifications.models import Notification
from app.domains.ops.models import DeadLetterTask, IdempotencyKey
from app.domains.outreach.models import OutreachMessage, Resume
from app.domains.profile.models import Profile
from app.domains.research.models import CompanyResearch, CompanyResearchVersion
from app.domains.settings.models import Setting
from app.domains.suppression.models import SuppressionEntry
from app.domains.threads.models import InboundMessage, Thread
from app.pipelines.models import PipelineRun, StageRun

__all__ = [
    "ActivityEntry",
    "Base",
    "Company",
    "CompanyResearch",
    "CompanyResearchVersion",
    "CompanySource",
    "Contact",
    "DeadLetterTask",
    "EmailEvent",
    "EmailQueue",
    "GmailSyncState",
    "IdempotencyKey",
    "InboundMessage",
    "Job",
    "LlmCall",
    "Notification",
    "OAuthToken",
    "OutreachMessage",
    "PipelineRun",
    "Profile",
    "Report",
    "Resume",
    "Setting",
    "StageRun",
    "SuppressionEntry",
    "Thread",
]
