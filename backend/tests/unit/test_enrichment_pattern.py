"""Unit tests for the pattern-inference email provider."""

from __future__ import annotations

import pytest

from app.integrations.enrichment.base import EnrichmentQuery
from app.integrations.enrichment.pattern import PatternProvider


async def _emails(query: EnrichmentQuery) -> list[str]:
    return [c.normalized() async for c in PatternProvider().find_emails(query)]


async def test_generates_common_permutations() -> None:
    emails = await _emails(
        EnrichmentQuery(full_name="Jane Doe", domain="acme.ai", first_name="Jane", last_name="Doe")
    )
    assert "jane.doe@acme.ai" in emails
    assert "jane@acme.ai" in emails
    assert "jdoe@acme.ai" in emails
    # every candidate is on the right domain and unverified
    assert all(e.endswith("@acme.ai") for e in emails)


async def test_first_pattern_has_highest_confidence() -> None:
    candidates = [
        c
        async for c in PatternProvider().find_emails(
            EnrichmentQuery(full_name="Jane Doe", domain="acme.ai")
        )
    ]
    top = max(candidates, key=lambda c: c.confidence)
    assert top.email == "jane.doe@acme.ai"
    assert all(c.verification_status == "unverified" for c in candidates)


async def test_known_pattern_from_config_wins() -> None:
    query = EnrichmentQuery(
        full_name="Jane Doe", domain="acme.ai", config={"known_pattern": "{f}{last}"}
    )
    candidates = [c async for c in PatternProvider().find_emails(query)]
    top = max(candidates, key=lambda c: c.confidence)
    assert top.email == "jdoe@acme.ai"


@pytest.mark.parametrize(
    "query",
    [
        EnrichmentQuery(full_name="Jane Doe", domain=""),
        EnrichmentQuery(full_name="", domain="acme.ai"),
        EnrichmentQuery(full_name="Madonna", domain="acme.ai"),
    ],
)
async def test_degrades_without_error(query: EnrichmentQuery) -> None:
    emails = await _emails(query)
    if query.full_name == "Madonna":
        assert emails == ["madonna@acme.ai"]  # single-token name -> first-only
    else:
        assert emails == []


async def test_accent_folded() -> None:
    emails = await _emails(EnrichmentQuery(full_name="José Núñez", domain="acme.ai"))
    assert "jose.nunez@acme.ai" in emails
