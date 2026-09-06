"""Reusable duplicate detection.

Two parts, both domain-agnostic (no imports from ``app.domains`` — enforced by
import-linter):

* pure normalizers - :func:`normalize_domain`, :func:`normalize_linkedin_url`,
  :func:`slugify`, :func:`normalize_name_key`;
* :class:`DuplicateMatcher` - exact and ``pg_trgm`` fuzzy lookups over any mapped
  class, given the model and columns to match on.

Domain repositories compose these into a ``find_duplicate()``. Discovery (M2) reuses
the same matcher. See DATABASE.md section 9 and DECISIONS.md ADR-011.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any
from urllib.parse import unquote, urlsplit

import tldextract
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

# Offline: use the bundled public-suffix snapshot, never fetch at runtime.
_tld_extract = tldextract.TLDExtract(suffix_list_urls=())

_NON_SLUG = re.compile(r"[^a-z0-9]+")
_WHITESPACE = re.compile(r"\s+")
_LINKEDIN = re.compile(r"linkedin\.com/(in|company|school|pub)/([^/?#]+)", re.IGNORECASE)

DEFAULT_FUZZY_THRESHOLD = 0.6


def slugify(value: str) -> str:
    """``"Acme AI, Inc."`` -> ``"acme-ai-inc"`` (accent-folded). Never empty."""
    slug = _NON_SLUG.sub("-", normalize_name_key(value)).strip("-")
    return slug or "company"


def normalize_domain(value: str | None) -> str | None:
    """Reduce a URL or hostname to its registrable domain, lower-cased.

    ``"https://www.Careers.Foo.co.uk/jobs"`` -> ``"foo.co.uk"``. Returns ``None``
    when nothing domain-like is present.
    """
    if not value:
        return None
    text = value.strip().lower()
    if not text:
        return None
    if "://" not in text:
        text = f"https://{text}"
    host = urlsplit(text).hostname
    if not host:
        return None
    registered = _tld_extract(host).top_domain_under_public_suffix
    return registered.lower() or None


def normalize_linkedin_url(value: str | None) -> str | None:
    """Canonicalize a LinkedIn profile/company URL, or ``None`` if it isn't one.

    ``"http://LinkedIn.com/in/Jane-Doe-123/"`` -> ``"https://www.linkedin.com/in/jane-doe-123"``.
    """
    if not value:
        return None
    match = _LINKEDIN.search(value.strip())
    if not match:
        return None
    kind = match.group(1).lower()
    if kind == "pub":
        kind = "in"
    slug = unquote(match.group(2)).strip().lower().rstrip("/")
    if not slug:
        return None
    return f"https://www.linkedin.com/{kind}/{slug}"


def normalize_name_key(value: str) -> str:
    """Accent-fold + lower + collapse whitespace, for same-name comparison."""
    folded = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return _WHITESPACE.sub(" ", folded.strip().lower())


class DuplicateMatcher:
    """Exact and fuzzy duplicate lookups over an arbitrary mapped class."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def exact[T](
        self,
        model: type[T],
        *conditions: ColumnElement[bool],
        extra: ColumnElement[bool] | None = None,
    ) -> T | None:
        """First row matching all ``conditions`` (AND). ``extra`` is always ANDed in."""
        stmt = select(model)
        for condition in conditions:
            stmt = stmt.where(condition)
        if extra is not None:
            stmt = stmt.where(extra)
        return self._session.scalars(stmt.limit(1)).first()

    def fuzzy_name[T](
        self,
        model: type[T],
        name_column: Any,
        name: str,
        *,
        threshold: float = DEFAULT_FUZZY_THRESHOLD,
        extra: ColumnElement[bool] | None = None,
    ) -> T | None:
        """Closest row by ``pg_trgm`` similarity above ``threshold`` (best first)."""
        if not name.strip():
            return None
        score = func.similarity(name_column, name)
        stmt = select(model).where(score > threshold)
        if extra is not None:
            stmt = stmt.where(extra)
        return self._session.scalars(stmt.order_by(score.desc()).limit(1)).first()
