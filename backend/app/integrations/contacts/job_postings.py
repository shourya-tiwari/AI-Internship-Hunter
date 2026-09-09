"""``job_postings`` - names surfaced in the company's own job descriptions.

JDs sometimes name the hiring manager or the person a role reports to
("You'll report to Jane Doe, our VP of Engineering", "Questions? Email
alex@acme.com"). This provider mines the description text the pipeline already
has - it makes no network calls.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator

from app.core.logging import get_logger
from app.integrations.contacts.base import (
    BaseContactProvider,
    ContactCandidate,
    ContactDiscoveryContext,
)
from app.integrations.contacts.registry import register

logger = get_logger(__name__)

_NAME = r"[A-Z][a-z'’.-]+(?: [A-Z][a-z'’.-]+){1,2}"
_TITLE = r"[A-Za-z/ ]{3,60}"

_REPORT_TO = re.compile(
    rf"report(?:ing|s)?\s+(?:directly\s+)?to\s+(?:our\s+)?(?P<name>{_NAME})"
    rf"(?:\s*,\s*(?:our\s+)?(?P<title>{_TITLE}))?",
    re.I,
)
_WORK_WITH = re.compile(
    rf"(?:work(?:ing)?\s+(?:closely\s+)?with|led\s+by|manager[:,]?)\s+(?:our\s+)?(?P<name>{_NAME})"
    rf"(?:\s*,\s*(?:our\s+)?(?P<title>{_TITLE}))?",
    re.I,
)
_HIRING_MGR = re.compile(rf"hiring\s+manager[:,]?\s+(?P<name>{_NAME})", re.I)
_EMAIL = re.compile(r"\b([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})\b")

_ROLE_KEYWORDS = (
    "engineer",
    "engineering",
    "technolog",
    "founder",
    "ai",
    "ml",
    "machine learning",
    "product",
    "technical",
)


def _title_ok(title: str | None) -> str | None:
    if not title:
        return None
    low = title.strip().lower()
    return title.strip() if any(k in low for k in _ROLE_KEYWORDS) else None


@register
class JobPostingsProvider(BaseContactProvider):
    key = "job_postings"
    requires_config = ()

    async def discover(self, ctx: ContactDiscoveryContext) -> AsyncIterator[ContactCandidate]:
        domain = (ctx.company.domain or "").lower()
        seen: set[str] = set()

        for text in ctx.job_texts:
            if not text:
                continue
            for pattern, base_title, confidence in (
                (_REPORT_TO, "Engineering Manager", 0.6),
                (_HIRING_MGR, "Hiring Manager", 0.55),
                (_WORK_WITH, None, 0.45),
            ):
                for match in pattern.finditer(text):
                    name = match.group("name").strip()
                    if name.lower() in seen:
                        continue
                    title = _title_ok(match.groupdict().get("title")) or base_title
                    if title is None:
                        continue
                    seen.add(name.lower())
                    yield ContactCandidate(
                        full_name=name,
                        role_title=title,
                        source_key="job_postings",
                        provenance="named in a job description",
                        confidence=confidence,
                    )

            # A work email on the company's own domain, mentioned in the JD.
            for email in _EMAIL.findall(text):
                low = email.lower()
                if domain and low.endswith("@" + domain) and low not in seen:
                    seen.add(low)
                    yield ContactCandidate(
                        full_name="",
                        role_title="Hiring Contact",
                        email=low,
                        source_key="job_postings",
                        provenance="work email published in a job description",
                        confidence=0.4,
                    )
