"""Integration tests for the companies API."""

from __future__ import annotations

from collections.abc import Callable

from fastapi.testclient import TestClient

Headers = dict[str, str]


def _create(client: TestClient, headers: Headers, **overrides: object) -> dict:
    body = {"name": "Acme AI", "website": "https://acme.ai", **overrides}
    resp = client.post("/api/v1/companies", json=body, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]


def test_create_company_derives_slug_and_domain(client: TestClient, owner_headers: Headers) -> None:
    data = _create(client, owner_headers, name="Acme AI, Inc.", website="https://www.acme.ai/x")
    assert data["slug"] == "acme-ai-inc"
    assert data["domain"] == "acme.ai"
    assert data["first_source_key"] == "manual"
    assert data["priority"] == "normal"
    assert data["counts"] == {
        "jobs": 0,
        "internships": 0,
        "contacts": 0,
        "contacts_with_email": 0,
    }


def test_create_rejects_unknown_ai_domain(client: TestClient, owner_headers: Headers) -> None:
    resp = client.post(
        "/api/v1/companies",
        json={"name": "X", "ai_domains": ["llm", "quantum"]},
        headers=owner_headers,
    )
    assert resp.status_code == 422
    assert "quantum" in resp.text


def test_duplicate_domain_is_conflict_with_existing_id(
    client: TestClient, owner_headers: Headers
) -> None:
    first = _create(client, owner_headers)
    resp = client.post(
        "/api/v1/companies",
        json={"name": "Acme AI Different Name", "website": "https://acme.ai"},
        headers=owner_headers,
    )
    assert resp.status_code == 409
    body = resp.json()
    assert body["existing_id"] == first["id"]
    assert body["resource"] == "company"


def test_duplicate_fuzzy_name_is_conflict(client: TestClient, owner_headers: Headers) -> None:
    _create(client, owner_headers, name="Acme AI", website=None, domain=None)
    resp = client.post("/api/v1/companies", json={"name": "Acme  AI"}, headers=owner_headers)
    assert resp.status_code == 409


def test_list_filters_sort_and_paginate(client: TestClient, owner_headers: Headers) -> None:
    _create(client, owner_headers, name="Alpha", website="https://alpha.ai", priority="dream")
    _create(client, owner_headers, name="Beta", website="https://beta.ai", priority="low")
    _create(client, owner_headers, name="Gamma", website="https://gamma.ai", priority="low")

    resp = client.get(
        "/api/v1/companies?priority=low&sort=name&page_size=1&page=2", headers=owner_headers
    )
    assert resp.status_code == 200
    body = resp.json()
    assert [c["name"] for c in body["data"]] == ["Gamma"]
    assert body["meta"] == {"page": 2, "page_size": 1, "total": 2, "total_pages": 2}


def test_list_search_matches_name_and_domain(client: TestClient, owner_headers: Headers) -> None:
    _create(client, owner_headers, name="Findable", website="https://needle.ai")
    _create(client, owner_headers, name="Other", website="https://haystack.ai")

    by_name = client.get("/api/v1/companies?q=findab", headers=owner_headers).json()
    by_domain = client.get("/api/v1/companies?q=needle", headers=owner_headers).json()
    assert {c["name"] for c in by_name["data"]} == {"Findable"}
    assert {c["name"] for c in by_domain["data"]} == {"Findable"}


def test_invalid_sort_field_is_400(client: TestClient, owner_headers: Headers) -> None:
    resp = client.get("/api/v1/companies?sort=secret", headers=owner_headers)
    assert resp.status_code == 400


def test_get_patch_and_counts(client: TestClient, owner_headers: Headers) -> None:
    company = _create(client, owner_headers)
    patched = client.patch(
        f"/api/v1/companies/{company['id']}",
        json={"priority": "dream", "ai_domains": ["llm", "rag"], "status": "researched"},
        headers=owner_headers,
    )
    assert patched.status_code == 200
    data = patched.json()["data"]
    assert data["priority"] == "dream"
    assert data["ai_domains"] == ["llm", "rag"]

    fetched = client.get(f"/api/v1/companies/{company['id']}", headers=owner_headers)
    assert fetched.json()["data"]["status"] == "researched"


def test_patch_rejects_unknown_field(client: TestClient, owner_headers: Headers) -> None:
    company = _create(client, owner_headers)
    resp = client.patch(
        f"/api/v1/companies/{company['id']}",
        json={"discovery_score": 99},
        headers=owner_headers,
    )
    assert resp.status_code == 422


def test_soft_delete_hides_from_list_and_allows_reuse(
    client: TestClient, owner_headers: Headers
) -> None:
    company = _create(client, owner_headers)
    cid = company["id"]
    assert client.delete(f"/api/v1/companies/{cid}", headers=owner_headers).status_code == 204
    assert client.get(f"/api/v1/companies/{cid}", headers=owner_headers).status_code == 404
    listed = client.get("/api/v1/companies", headers=owner_headers).json()
    assert listed["meta"]["total"] == 0
    # domain is free again after a soft delete
    again = client.post(
        "/api/v1/companies",
        json={"name": "Acme AI", "website": "https://acme.ai"},
        headers=owner_headers,
    )
    assert again.status_code == 201


def test_delete_with_suppress_blocks_future_domain(
    client: TestClient, owner_headers: Headers, db_session: object
) -> None:
    company = _create(client, owner_headers)
    client.delete(f"/api/v1/companies/{company['id']}?suppress=true", headers=owner_headers)
    from app.domains.suppression.service import SuppressionService

    assert SuppressionService(db_session).is_suppressed("someone@acme.ai") is True  # type: ignore[arg-type]


def test_requires_auth(client: TestClient) -> None:
    assert client.get("/api/v1/companies").status_code == 401
    assert client.post("/api/v1/companies", json={"name": "x"}).status_code == 401


def test_nested_subresources_start_empty(
    client: TestClient, owner_headers: Headers, make_company: Callable[..., dict]
) -> None:
    company = make_company()
    jobs = client.get(f"/api/v1/companies/{company['id']}/jobs", headers=owner_headers)
    contacts = client.get(f"/api/v1/companies/{company['id']}/contacts", headers=owner_headers)
    assert jobs.json()["meta"]["total"] == 0
    assert contacts.json()["meta"]["total"] == 0
