"""Integration tests for the jobs API."""

from __future__ import annotations

from collections.abc import Callable

from fastapi.testclient import TestClient

Headers = dict[str, str]


def _create(client: TestClient, headers: Headers, company_id: str, **overrides: object) -> dict:
    body = {
        "company_id": company_id,
        "title": "Software Engineer",
        "url": "https://boards.example.com/jobs/1",
        **overrides,
    }
    resp = client.post("/api/v1/jobs", json=body, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]


def test_create_classifies_internship(
    client: TestClient, owner_headers: Headers, make_company: Callable[..., dict]
) -> None:
    company = make_company()
    data = _create(
        client,
        owner_headers,
        company["id"],
        title="Machine Learning Intern (Summer 2027)",
    )
    assert data["is_internship"] is True
    assert data["is_early_career"] is True
    assert data["status"] == "open"


def test_explicit_flag_overrides_classifier(
    client: TestClient, owner_headers: Headers, make_company: Callable[..., dict]
) -> None:
    company = make_company()
    data = _create(
        client, owner_headers, company["id"], title="Senior Engineer", is_internship=True
    )
    assert data["is_internship"] is True


def test_duplicate_url_is_conflict(
    client: TestClient, owner_headers: Headers, make_company: Callable[..., dict]
) -> None:
    company = make_company()
    first = _create(client, owner_headers, company["id"])
    resp = client.post(
        "/api/v1/jobs",
        json={
            "company_id": company["id"],
            "title": "Same posting different title",
            "url": "https://boards.example.com/jobs/1",
        },
        headers=owner_headers,
    )
    assert resp.status_code == 409
    assert resp.json()["existing_id"] == first["id"]


def test_duplicate_ats_id_is_conflict(
    client: TestClient, owner_headers: Headers, make_company: Callable[..., dict]
) -> None:
    company = make_company()
    _create(
        client,
        owner_headers,
        company["id"],
        url="https://x.com/a",
        ats_provider="greenhouse",
        ats_job_id="4321",
    )
    resp = client.post(
        "/api/v1/jobs",
        json={
            "company_id": company["id"],
            "title": "Dup",
            "url": "https://x.com/b",
            "ats_provider": "greenhouse",
            "ats_job_id": "4321",
        },
        headers=owner_headers,
    )
    assert resp.status_code == 409


def test_invalid_employment_type_is_422(
    client: TestClient, owner_headers: Headers, make_company: Callable[..., dict]
) -> None:
    company = make_company()
    resp = client.post(
        "/api/v1/jobs",
        json={
            "company_id": company["id"],
            "title": "x",
            "url": "https://x.com/z",
            "employment_type": "freelance",
        },
        headers=owner_headers,
    )
    assert resp.status_code == 422


def test_list_filters_and_company_scope(
    client: TestClient, owner_headers: Headers, make_company: Callable[..., dict]
) -> None:
    a, b = make_company(), make_company()
    _create(client, owner_headers, a["id"], title="ML Intern", url="https://x.com/1")
    _create(client, owner_headers, a["id"], title="Staff Engineer", url="https://x.com/2")
    _create(client, owner_headers, b["id"], title="Data Intern", url="https://x.com/3")

    interns = client.get(
        f"/api/v1/jobs?company_id={a['id']}&is_internship=true", headers=owner_headers
    ).json()
    assert {j["title"] for j in interns["data"]} == {"ML Intern"}

    scoped = client.get(f"/api/v1/companies/{b['id']}/jobs", headers=owner_headers).json()
    assert {j["title"] for j in scoped["data"]} == {"Data Intern"}


def test_patch_and_delete(
    client: TestClient, owner_headers: Headers, make_company: Callable[..., dict]
) -> None:
    company = make_company()
    job = _create(client, owner_headers, company["id"])
    patched = client.patch(
        f"/api/v1/jobs/{job['id']}", json={"status": "closed"}, headers=owner_headers
    )
    assert patched.json()["data"]["status"] == "closed"
    assert client.delete(f"/api/v1/jobs/{job['id']}", headers=owner_headers).status_code == 204
    assert client.get(f"/api/v1/jobs/{job['id']}", headers=owner_headers).status_code == 404


def test_job_counts_on_company(
    client: TestClient, owner_headers: Headers, make_company: Callable[..., dict]
) -> None:
    company = make_company()
    _create(client, owner_headers, company["id"], title="ML Intern", url="https://x.com/1")
    _create(client, owner_headers, company["id"], title="Senior Eng", url="https://x.com/2")
    data = client.get(f"/api/v1/companies/{company['id']}", headers=owner_headers).json()["data"]
    assert data["counts"] == {
        "jobs": 2,
        "internships": 1,
        "contacts": 0,
        "contacts_with_email": 0,
    }


def test_requires_auth(client: TestClient) -> None:
    assert client.get("/api/v1/jobs").status_code == 401
