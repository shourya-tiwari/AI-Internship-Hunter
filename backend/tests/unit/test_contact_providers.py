"""Unit tests for the people-finder providers (site_pages, job_postings)."""

from __future__ import annotations

from app.integrations.contacts.base import CompanyBrief, ContactDiscoveryContext
from app.integrations.contacts.job_postings import JobPostingsProvider
from app.integrations.contacts.site_pages import SitePagesProvider, _extract_people
from tests.fakes.http import FakeHTTPClient

_TEAM_HTML = """
<html><body>
  <section class="team">
    <div class="team-member">
      <h3>Priya Nair</h3>
      <p>Co-Founder &amp; CTO</p>
      <a href="https://www.linkedin.com/in/priya-nair/">LinkedIn</a>
    </div>
    <div class="team-member">
      <h3>Sam Okafor</h3>
      <p>Head of Engineering</p>
      <a href="mailto:sam@acme.ai">Email</a>
    </div>
    <div class="team-member">
      <h3>Dana Lee</h3>
      <p>Marketing Manager</p>
    </div>
  </section>
</body></html>
"""


def test_extract_people_filters_to_relevant_roles() -> None:
    people = _extract_people(_TEAM_HTML, "https://acme.ai/team")
    names = {p.full_name for p in people}
    assert "Priya Nair" in names
    assert "Sam Okafor" in names
    assert "Dana Lee" not in names  # marketing is not an engineering decision-maker

    priya = next(p for p in people if p.full_name == "Priya Nair")
    assert priya.linkedin_url == "https://www.linkedin.com/in/priya-nair"
    sam = next(p for p in people if p.full_name == "Sam Okafor")
    assert sam.email == "sam@acme.ai"
    assert all(p.source_key == "site_pages" and p.provenance for p in people)


async def test_site_pages_provider_crawls_seeded_urls() -> None:
    client = FakeHTTPClient({"https://acme.ai/team": _TEAM_HTML})
    ctx = ContactDiscoveryContext(
        client=client,
        company=CompanyBrief(name="Acme AI", domain="acme.ai", website="https://acme.ai"),
    )
    found = [c async for c in SitePagesProvider().discover(ctx)]
    assert {c.full_name for c in found} == {"Priya Nair", "Sam Okafor"}
    assert "https://acme.ai/team" in client.requested


async def test_job_postings_extracts_named_manager() -> None:
    ctx = ContactDiscoveryContext(
        client=FakeHTTPClient(),
        company=CompanyBrief(name="Acme AI", domain="acme.ai"),
        job_texts=[
            "You will report to Jordan Blake, our VP of Engineering. "
            "Questions? Email hiring@acme.ai for details."
        ],
    )
    found = [c async for c in JobPostingsProvider().discover(ctx)]
    names = {c.full_name for c in found}
    assert "Jordan Blake" in names
    jordan = next(c for c in found if c.full_name == "Jordan Blake")
    assert "engineering" in (jordan.role_title or "").lower()
    assert any(c.email == "hiring@acme.ai" for c in found)
