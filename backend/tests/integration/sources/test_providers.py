"""Contract tests: each provider parses its recorded fixture into RawCompany/RawJob."""

from __future__ import annotations

import httpx

from app.integrations.sources.ashby import AshbyProvider
from app.integrations.sources.careers_page import CareersPageProvider
from app.integrations.sources.greenhouse import GreenhouseProvider
from app.integrations.sources.lever import LeverProvider
from app.integrations.sources.rss import RssProvider
from app.integrations.sources.vc_portfolio import VcPortfolioProvider
from app.integrations.sources.yc import YCProvider

from .conftest import collect, load_fixture, load_json_fixture

_JSON = {"content-type": "application/json"}


async def test_greenhouse(make_context) -> None:
    jobs = httpx.Response(200, json=load_json_fixture("greenhouse_jobs.json"))
    board = httpx.Response(200, json=load_json_fixture("greenhouse_board.json"))
    ctx = make_context(
        {"/boards/acme/jobs": jobs, "/boards/acme": board},
        {"boards": ["acme"]},
    )
    companies = await collect(GreenhouseProvider(), ctx)
    assert len(companies) == 1
    company = companies[0]
    assert company.name == "Acme AI"
    assert company.source_key == "greenhouse"
    assert {j.ats_job_id for j in company.jobs} == {"4011", "4012"}  # the URL-less one is dropped
    intern = next(j for j in company.jobs if j.ats_job_id == "4011")
    assert intern.location == "Remote - US"
    assert intern.posted_at is not None and intern.posted_at.year == 2026


async def test_lever(make_context) -> None:
    ctx = make_context(
        {"/postings/beta": httpx.Response(200, json=load_json_fixture("lever_postings.json"))},
        {"sites": ["beta"]},
    )
    companies = await collect(LeverProvider(), ctx)
    assert companies[0].name == "Beta"
    jobs = {j.ats_job_id: j for j in companies[0].jobs}
    assert jobs["abc-123"].employment_type == "internship"
    assert jobs["def-456"].is_remote is True
    assert jobs["abc-123"].posted_at is not None


async def test_ashby(make_context) -> None:
    ctx = make_context(
        {"/job-board/gamma": httpx.Response(200, json=load_json_fixture("ashby_board.json"))},
        {"boards": ["gamma"]},
    )
    companies = await collect(AshbyProvider(), ctx)
    assert companies[0].name == "Gamma Labs"
    jobs = {j.ats_job_id: j for j in companies[0].jobs}
    assert jobs["job_1"].title == "ML Infrastructure Intern"
    assert jobs["job_2"].url.endswith("/apply")  # falls back to applyUrl


async def test_yc_filters_batch_and_inactive(make_context) -> None:
    ctx = make_context(
        {"/tags/": httpx.Response(200, json=load_json_fixture("yc_tag.json"))},
        {"tags": ["artificial-intelligence"], "batches": ["W24"]},
    )
    companies = await collect(YCProvider(), ctx)
    assert [c.name for c in companies] == ["Delta AI"]
    assert companies[0].website == "https://delta.ai"
    assert companies[0].size_hint == 8
    assert "generative-media" in companies[0].ai_domain_hints


async def test_yc_dedupes_across_tags(make_context) -> None:
    ctx = make_context(
        {"/tags/": httpx.Response(200, json=load_json_fixture("yc_tag.json"))},
        {"tags": ["artificial-intelligence", "machine-learning"]},
    )
    companies = await collect(YCProvider(), ctx)
    assert sorted(c.name for c in companies) == ["Delta AI", "Epsilon"]


async def test_rss(make_context) -> None:
    ctx = make_context(
        {"https://eta.ai/feed": httpx.Response(200, text=load_fixture("careers.rss"))},
        {"feeds": [{"url": "https://eta.ai/feed", "company": "Eta AI", "domain": "eta.ai"}]},
    )
    companies = await collect(RssProvider(), ctx)
    assert companies[0].name == "Eta AI"
    assert companies[0].domain == "eta.ai"
    titles = {j.title for j in companies[0].jobs}
    assert titles == {"NLP Research Intern", "Senior ML Engineer"}
    assert all(j.posted_at is not None for j in companies[0].jobs)


_CAREERS_PAGE = {
    "url": "https://zeta.dev/careers",
    "company": "Zeta Robotics",
    "domain": "zeta.dev",
}


async def test_careers_page_heuristic(make_context) -> None:
    ctx = make_context(
        {"https://zeta.dev/careers": httpx.Response(200, text=load_fixture("careers.html"))},
        {"pages": [_CAREERS_PAGE]},
    )
    companies = await collect(CareersPageProvider(), ctx)
    jobs = companies[0].jobs
    assert {j.title for j in jobs} == {
        "Robotics Perception Engineer",
        "Software Engineering Intern",
    }
    # the /about link is filtered out, and the duplicate role is de-duplicated
    assert len(jobs) == 2


async def test_careers_page_with_selector_override(make_context) -> None:
    ctx = make_context(
        {"https://zeta.dev/careers": httpx.Response(200, text=load_fixture("careers.html"))},
        {
            "pages": [_CAREERS_PAGE],
            "overrides": {"zeta.dev": {"job_link_selector": "ul.jobs li a"}},
        },
    )
    companies = await collect(CareersPageProvider(), ctx)
    # the selector picks every anchor including /about
    assert len(companies[0].jobs) == 3


async def test_vc_portfolio_css(make_context) -> None:
    page = httpx.Response(200, text=load_fixture("vc_portfolio.html"))
    ctx = make_context(
        {"https://fund.example/portfolio": page},
        {
            "funds": [
                {
                    "key": "examplefund",
                    "url": "https://fund.example/portfolio",
                    "extractor": {
                        "type": "css",
                        "row": ".portfolio-item",
                        "name": ".portfolio-item__name",
                        "link": "a",
                    },
                }
            ]
        },
    )
    companies = await collect(VcPortfolioProvider(), ctx)
    names = {c.name for c in companies}
    assert names == {"Theta Systems", "Iota Health"}  # the empty-name row is skipped
    theta = next(c for c in companies if c.name == "Theta Systems")
    assert theta.website == "https://theta.systems"


async def test_provider_isolates_bad_config(make_context) -> None:
    ctx = make_context(
        {
            "/boards/good/jobs": httpx.Response(200, json={"jobs": []}),
            "/boards/good": httpx.Response(200, json={"name": "Good Co"}),
        },
        {"boards": ["good", "missing"]},
    )
    companies = await collect(GreenhouseProvider(), ctx)
    assert [c.name for c in companies] == ["Good Co"]
