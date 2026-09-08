"""Grounding context for company research (ARCHITECTURE.md section 6).

Assembles only trustworthy, source-attributed material - the company's own site,
its tracked jobs, payloads already captured by discovery, and (optionally) a
Google News RSS lookup - and renders it with explicit ``SOURCE:`` headers so the
model can cite. Every fetch is best-effort: failures are logged and skipped, never
raised, so the stage degrades gracefully (and runs fully offline in CI).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import quote_plus

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.discovery import ProfileSnapshot
from app.core.http import PoliteClientError
from app.core.logging import get_logger
from app.domains.companies.models import Company, CompanySource
from app.domains.jobs.models import Job

logger = get_logger(__name__)

_WS_RE = re.compile(r"\s+")
_MAX_BLOCK_CHARS = 4000
_MAX_JOBS = 8
_MAX_NEWS = 5


class HttpFetcher(Protocol):
    """The slice of ``PoliteClient`` the context builder needs (fakeable in tests)."""

    async def get_text(self, url: str, **kwargs: Any) -> str: ...

    async def aclose(self) -> None: ...


def _visible_text(html: str, *, limit: int = _MAX_BLOCK_CHARS) -> str:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript", "template", "svg"]):
        tag.decompose()
    text = _WS_RE.sub(" ", soup.get_text(" ", strip=True)).strip()
    return text[:limit]


@dataclass(slots=True)
class ContextBlock:
    label: str
    text: str
    url: str | None = None


@dataclass(slots=True)
class ResearchContext:
    company_name: str
    domain: str | None
    ai_domains: list[str]
    profile_summary: str
    blocks: list[ContextBlock] = field(default_factory=list)
    sources: list[dict[str, str]] = field(default_factory=list)

    def add_source(self, url: str, title: str, kind: str) -> None:
        if url and not any(s["url"] == url for s in self.sources):
            self.sources.append({"url": url, "title": title, "kind": kind})

    def render(self) -> str:
        if not self.blocks:
            return "(no external context could be retrieved - say so and lower confidence)"
        parts = []
        for block in self.blocks:
            header = f"### {block.label}"
            if block.url:
                header += f"\nSOURCE: {block.url}"
            parts.append(f"{header}\n{block.text}")
        return "\n\n".join(parts)

    def cache_payload(self) -> dict[str, object]:
        """Deterministic, timestamp-free representation for the response-cache key."""
        return {
            "company": self.company_name.lower().strip(),
            "domain": (self.domain or "").lower(),
            "ai_domains": sorted(self.ai_domains),
            "profile": self.profile_summary.strip(),
            "blocks": [
                {"label": b.label, "url": (b.url or "").lower(), "text": b.text}
                for b in self.blocks
            ],
        }

    def cache_fingerprint(self) -> str:
        return json.dumps(self.cache_payload(), sort_keys=True, separators=(",", ":"))


def profile_summary(session: Session) -> str:
    from app.domains.profile.repository import ProfileRepository

    profile = ProfileRepository(session).get()
    if profile is None:
        return "(no candidate profile set)"
    bits = [
        profile.headline or "",
        profile.summary or "",
        "skills: " + ", ".join(s.get("name", "") for s in (profile.skills or []) if s.get("name")),
        "target roles: " + ", ".join(profile.target_roles or []),
        "target locations: " + ", ".join(profile.target_locations or []),
    ]
    return (
        _WS_RE.sub(" ", " | ".join(b for b in bits if b.strip())).strip() or "(profile is sparse)"
    )


async def _fetch_page(client: HttpFetcher, url: str, label: str, ctx: ResearchContext) -> None:
    try:
        html = await client.get_text(url)
    except (PoliteClientError, httpx.HTTPError, ValueError) as exc:
        logger.info("research_context_fetch_failed", url=url, error=str(exc))
        return
    text = _visible_text(html)
    if len(text) < 40:
        return
    ctx.blocks.append(ContextBlock(label=label, text=text, url=url))
    ctx.add_source(url, label, "website")


async def _fetch_news(client: HttpFetcher, name: str, ctx: ResearchContext) -> None:
    import feedparser

    query = quote_plus(f'"{name}"')
    url = f"https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en"
    try:
        raw = await client.get_text(url, check_robots=False)
    except (PoliteClientError, httpx.HTTPError) as exc:
        logger.info("research_context_news_failed", company=name, error=str(exc))
        return
    feed = feedparser.parse(raw)
    items = [
        f"- {e.get('title', '').strip()} ({e.get('published', '')})"
        for e in feed.entries[:_MAX_NEWS]
        if e.get("title")
    ]
    if items:
        ctx.blocks.append(
            ContextBlock(label="Recent news headlines", text="\n".join(items), url=url)
        )
        ctx.add_source(url, "Google News", "news")


def _add_jobs(session: Session, company: Company, ctx: ResearchContext) -> None:
    jobs = list(
        session.scalars(
            select(Job)
            .where(Job.company_id == company.id, Job.status != "closed")
            .order_by(Job.posted_at.desc().nullslast())
            .limit(_MAX_JOBS)
        ).all()
    )
    if not jobs:
        return
    lines = []
    for job in jobs:
        desc = _WS_RE.sub(" ", (job.description or "")).strip()[:600]
        lines.append(f"- {job.title} ({job.location or 'n/a'}): {desc}")
        if job.url:
            ctx.add_source(job.url, job.title, "job")
    ctx.blocks.append(ContextBlock(label="Tracked job postings", text="\n".join(lines)))


def _add_discovery_payloads(session: Session, company: Company, ctx: ResearchContext) -> None:
    sources = list(
        session.scalars(select(CompanySource).where(CompanySource.company_id == company.id)).all()
    )
    snippets = []
    for src in sources:
        if src.url:
            ctx.add_source(src.url, src.source_key, "discovery")
        if src.raw_payload:
            blob = _WS_RE.sub(" ", json.dumps(src.raw_payload, default=str))[:1200]
            snippets.append(f"[{src.source_key}] {blob}")
    if snippets:
        ctx.blocks.append(ContextBlock(label="Discovery source data", text="\n".join(snippets)))


async def build_context(
    session: Session,
    company: Company,
    *,
    client: HttpFetcher,
    profile: ProfileSnapshot | None = None,
    news_enabled: bool = True,
) -> ResearchContext:
    ctx = ResearchContext(
        company_name=company.name,
        domain=company.domain,
        ai_domains=list(company.ai_domains or []),
        profile_summary=profile_summary(session),
    )

    seen: set[str] = set()
    for url, label in (
        (company.website, "Company homepage"),
        (company.careers_url, "Careers page"),
    ):
        if url and url not in seen:
            seen.add(url)
            await _fetch_page(client, url, label, ctx)
    if company.website and company.website.rstrip("/") + "/about" not in seen:
        await _fetch_page(client, company.website.rstrip("/") + "/about", "About page", ctx)

    _add_jobs(session, company, ctx)
    _add_discovery_payloads(session, company, ctx)

    if news_enabled:
        await _fetch_news(client, company.name, ctx)

    return ctx
