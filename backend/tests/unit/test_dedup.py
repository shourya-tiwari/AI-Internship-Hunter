"""Unit tests for the reusable normalizers in app.core.dedup."""

from __future__ import annotations

import pytest

from app.core.dedup import (
    normalize_domain,
    normalize_linkedin_url,
    normalize_name_key,
    slugify,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("https://www.acme.ai/careers", "acme.ai"),
        ("http://ACME.AI", "acme.ai"),
        ("acme.ai", "acme.ai"),
        ("careers.acme.ai", "acme.ai"),
        ("https://jobs.acme.ai:8443/x?y=1#z", "acme.ai"),
        ("https://www.foo.co.uk/team", "foo.co.uk"),
        ("mail.google.com", "google.com"),
        ("  Acme.AI/  ", "acme.ai"),
        ("", None),
        (None, None),
        ("not a url", None),
        ("localhost", None),
    ],
)
def test_normalize_domain(value: str | None, expected: str | None) -> None:
    assert normalize_domain(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("https://www.linkedin.com/in/jane-doe", "https://www.linkedin.com/in/jane-doe"),
        ("http://linkedin.com/in/Jane-Doe-123/", "https://www.linkedin.com/in/jane-doe-123"),
        (
            "https://in.linkedin.com/in/jane?originalSubdomain=in",
            "https://www.linkedin.com/in/jane",
        ),
        ("linkedin.com/company/Acme-AI", "https://www.linkedin.com/company/acme-ai"),
        ("https://www.linkedin.com/pub/john/1/2/3", "https://www.linkedin.com/in/john"),
        ("https://twitter.com/jane", None),
        ("", None),
        (None, None),
    ],
)
def test_normalize_linkedin_url(value: str | None, expected: str | None) -> None:
    assert normalize_linkedin_url(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Acme AI, Inc.", "acme-ai-inc"),
        ("  Hello   World  ", "hello-world"),
        ("Étoile & Co", "etoile-co"),
        ("!!!", "company"),
        ("", "company"),
    ],
)
def test_slugify(value: str, expected: str) -> None:
    assert slugify(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("José  García", "jose garcia"),
        ("  JANE   DOE ", "jane doe"),
        ("Renée Élise", "renee elise"),
    ],
)
def test_normalize_name_key(value: str, expected: str) -> None:
    assert normalize_name_key(value) == expected
