"""Pattern-inference email provider (ADR-012 / ADR-026).

Emits the common ``local-part @ domain`` permutations for a person, each with a
prior confidence. Per ADR-012 a bare pattern guess is **never** send-eligible on
its own - the pipeline must verify it (MX/SMTP) before it can be promoted. This
provider only proposes; it never asserts deliverability.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import AsyncIterator

from app.integrations.enrichment.base import BaseEnrichmentProvider, EmailCandidate, EnrichmentQuery
from app.integrations.enrichment.registry import register

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def _slug(value: str) -> str:
    folded = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return _NON_ALNUM.sub("", folded.strip().lower())


def _split_name(query: EnrichmentQuery) -> tuple[str, str]:
    first = _slug(query.first_name or "")
    last = _slug(query.last_name or "")
    if first and last:
        return first, last
    tokens = [_slug(p) for p in query.full_name.split() if _slug(p)]
    if len(tokens) >= 2:
        return tokens[0], tokens[-1]
    if tokens:
        return tokens[0], ""
    return "", ""


#: (template, confidence). Ordered most-common first.
_PATTERNS: tuple[tuple[str, float], ...] = (
    ("{first}.{last}", 0.55),
    ("{first}", 0.35),
    ("{f}{last}", 0.30),
    ("{first}{last}", 0.22),
    ("{first}_{last}", 0.18),
    ("{last}.{first}", 0.12),
    ("{f}.{last}", 0.12),
    ("{last}", 0.08),
)


@register
class PatternProvider(BaseEnrichmentProvider):
    key = "pattern"
    requires_config = ()

    async def find_emails(self, query: EnrichmentQuery) -> AsyncIterator[EmailCandidate]:
        domain = (query.domain or "").strip().lower().lstrip("@")
        if not domain:
            return
        first, last = _split_name(query)
        if not first:
            return

        seen: set[str] = set()
        known = str(query.config.get("known_pattern") or "").strip()
        patterns: list[tuple[str, float]] = list(_PATTERNS)
        if known:
            patterns.insert(0, (known, 0.7))

        for template, confidence in patterns:
            try:
                local = template.format(first=first, last=last, f=first[:1], l=last[:1])
            except (KeyError, IndexError):
                continue
            local = local.strip(".-_")
            if not local or (not last and "{last}" in template):
                continue
            email = f"{local}@{domain}"
            if email in seen:
                continue
            seen.add(email)
            yield EmailCandidate(
                email=email,
                provider="pattern",
                confidence=confidence,
                verification_method="none",
                verification_status="unverified",
                provenance=f"name+domain permutation ({template})",
            )
