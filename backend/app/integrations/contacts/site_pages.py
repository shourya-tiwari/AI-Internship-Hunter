"""``site_pages`` - find people on a company's own about / team / leadership pages.

Heuristic and best-effort: every fetch failure is logged and skipped so the
provider degrades gracefully (and runs offline in CI with a fake client). It only
yields *public* data already published on the company's site (compliance.md).
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Iterable
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup, Tag

from app.core.dedup import normalize_linkedin_url
from app.core.http import PoliteClientError
from app.core.logging import get_logger
from app.integrations.contacts.base import (
    BaseContactProvider,
    ContactCandidate,
    ContactDiscoveryContext,
)
from app.integrations.contacts.registry import register

logger = get_logger(__name__)

_WS = re.compile(r"\s+")
_NAME_RE = re.compile(r"^[A-Z][A-Za-z'’.-]+(?: [A-Z][A-Za-z'’.-]+){1,2}$")
_SPLIT_TITLE = re.compile(r"\s*(?:[-–—·|,])\s*")

_RELEVANT = (
    "founder",
    "co-founder",
    "cofounder",
    "cto",
    "chief technology",
    "ceo",
    "chief executive",
    "vp of engineering",
    "vp engineering",
    "vice president of engineering",
    "head of engineering",
    "director of engineering",
    "engineering manager",
    "eng manager",
    "head of ai",
    "head of ml",
    "head of machine learning",
    "ai lead",
    "ml lead",
    "machine learning lead",
    "tech lead",
    "technical lead",
    "principal engineer",
    "staff engineer",
    "head of talent",
    "head of people",
    "technical recruiter",
    "talent acquisition",
    "hiring manager",
)

_PATH_HINTS = (
    "/about",
    "/about-us",
    "/team",
    "/our-team",
    "/company",
    "/company/team",
    "/about/team",
    "/people",
    "/leadership",
    "/who-we-are",
)
_LINK_TEXT_HINTS = ("team", "about", "people", "leadership", "who we are", "our story", "company")
_CARD_HINT_RE = re.compile(r"team|member|person|bio|profile|employee|staff|leader|founder", re.I)
_MAX_PAGES = 6


def _clean(text: str) -> str:
    return _WS.sub(" ", text).strip()


def _dedup(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _is_relevant(title: str) -> bool:
    low = title.lower()
    return any(k in low for k in _RELEVANT)


def _looks_like_name(text: str) -> bool:
    return bool(_NAME_RE.match(text)) and len(text) <= 60


def _seed_urls(ctx: ContactDiscoveryContext) -> list[str]:
    urls: list[str] = []
    base = ctx.company.website or (f"https://{ctx.company.domain}" if ctx.company.domain else None)
    for candidate in (ctx.company.website, ctx.company.careers_url):
        if candidate:
            urls.append(candidate)
    if base:
        root = base.rstrip("/")
        urls.extend(root + hint for hint in _PATH_HINTS)
    return _dedup(urls)


def _discover_links(html: str, page_url: str) -> list[str]:
    soup = BeautifulSoup(html, "lxml")
    origin = "{0.scheme}://{0.netloc}".format(urlsplit(page_url))
    out: list[str] = []
    for anchor in soup.find_all("a", href=True):
        text = _clean(anchor.get_text()).lower()
        href = str(anchor["href"])
        if not any(h in text for h in _LINK_TEXT_HINTS) and not any(
            h in href.lower() for h in ("team", "about", "people", "leadership")
        ):
            continue
        absolute = urljoin(page_url, href)
        if absolute.startswith(origin):
            out.append(absolute.split("#")[0])
    return _dedup(out)


def _profile_links(node: Tag) -> tuple[str | None, str | None, str | None]:
    linkedin = github = mailto = None
    for anchor in node.find_all("a", href=True):
        href = str(anchor["href"])
        low = href.lower()
        if "linkedin.com" in low and not linkedin:
            linkedin = normalize_linkedin_url(href) or href
        elif "github.com" in low and not github:
            github = href.split("?")[0]
        elif low.startswith("mailto:") and not mailto:
            mailto = href[7:].split("?")[0].strip().lower()
    return linkedin, github, mailto


def _pairs_from_text(text: str) -> Iterable[tuple[str, str]]:
    """`Name - Title` / `Name, Title` / `Name<newline>Title` blocks."""
    for chunk in re.split(r"\n{2,}|\r\n\r\n", text):
        lines = [_clean(part) for part in re.split(r"\n|\r", chunk) if _clean(part)]
        if len(lines) >= 2 and _looks_like_name(lines[0]) and _is_relevant(lines[1]):
            yield lines[0], lines[1]
            continue
        for line in lines:
            parts = _SPLIT_TITLE.split(line, maxsplit=1)
            if len(parts) == 2 and _looks_like_name(parts[0]) and _is_relevant(parts[1]):
                yield parts[0], parts[1]


def _extract_people(html: str, source_url: str) -> list[ContactCandidate]:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript", "template", "svg"]):
        tag.decompose()

    found: dict[str, ContactCandidate] = {}

    def _add(name: str, title: str, node: Tag | None) -> None:
        name = _clean(name)
        title = _clean(title)
        if not _looks_like_name(name) or not _is_relevant(title):
            return
        key = name.lower()
        if key in found:
            return
        linkedin = github = mailto = None
        if node is not None:
            linkedin, github, mailto = _profile_links(node)
        found[key] = ContactCandidate(
            full_name=name,
            role_title=title,
            linkedin_url=linkedin,
            github_url=github,
            email=mailto,
            source_key="site_pages",
            source_url=source_url,
            provenance=f"listed on {source_url}",
            confidence=0.7
            if any(p in source_url.lower() for p in ("team", "leadership"))
            else 0.55,
        )

    # 1. structured "team member" cards
    for card in soup.find_all(class_=_CARD_HINT_RE):
        heading = card.find(["h1", "h2", "h3", "h4", "h5", "strong", "b"])
        name = _clean(heading.get_text()) if isinstance(heading, Tag) else ""
        card_text = _clean(card.get_text(" "))
        title = ""
        for line in _SPLIT_TITLE.split(card_text):
            if _is_relevant(line):
                title = line
                break
        if name and title:
            _add(name, title, card)

    # 2. free-text "Name - Title" pairs across the page
    for name, title in _pairs_from_text(soup.get_text("\n")):
        _add(name, title, None)

    return list(found.values())


@register
class SitePagesProvider(BaseContactProvider):
    key = "site_pages"
    requires_config = ()

    async def discover(self, ctx: ContactDiscoveryContext) -> AsyncIterator[ContactCandidate]:
        queue = _seed_urls(ctx)
        visited: set[str] = set()
        emitted: set[str] = set()
        pages_left = _MAX_PAGES

        while queue and pages_left > 0:
            url = queue.pop(0)
            if url in visited:
                continue
            visited.add(url)
            pages_left -= 1
            try:
                html = await ctx.client.get_text(url)
            except (PoliteClientError, httpx.HTTPError, ValueError) as exc:
                logger.info("site_pages_fetch_failed", url=url, error=str(exc))
                continue

            for extra in _discover_links(html, url):
                if extra not in visited and extra not in queue and len(queue) < _MAX_PAGES:
                    queue.append(extra)

            for candidate in _extract_people(html, url):
                if candidate.full_name.lower() in emitted:
                    continue
                emitted.add(candidate.full_name.lower())
                yield candidate
