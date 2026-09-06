"""Integration tests for the contacts API."""

from __future__ import annotations

from collections.abc import Callable

from fastapi.testclient import TestClient

Headers = dict[str, str]


def _create(client: TestClient, headers: Headers, company_id: str, **overrides: object) -> dict:
    body = {"company_id": company_id, "full_name": "Jane Doe", **overrides}
    resp = client.post("/api/v1/contacts", json=body, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]


def test_create_classifies_role_and_splits_name(
    client: TestClient, owner_headers: Headers, make_company: Callable[..., dict]
) -> None:
    company = make_company()
    data = _create(
        client,
        owner_headers,
        company["id"],
        full_name="María José García",
        role_title="Head of Engineering",
    )
    assert data["role_category"] == "head_engineering"
    assert data["seniority"] == "director"
    assert data["is_decision_maker"] is True
    assert data["first_name"] == "María"
    assert data["last_name"] == "García"


def test_explicit_role_category_overrides_classifier(
    client: TestClient, owner_headers: Headers, make_company: Callable[..., dict]
) -> None:
    company = make_company()
    data = _create(
        client,
        owner_headers,
        company["id"],
        role_title="Software Engineer",
        role_category="cto",
    )
    assert data["role_category"] == "cto"
    assert data["is_decision_maker"] is True


def test_unknown_company_is_422(client: TestClient, owner_headers: Headers) -> None:
    resp = client.post(
        "/api/v1/contacts",
        json={"company_id": "00000000-0000-0000-0000-000000000000", "full_name": "X"},
        headers=owner_headers,
    )
    assert resp.status_code == 422
    assert resp.json()["errors"][0]["field"] == "company_id"


def test_duplicate_same_name_same_company_is_conflict(
    client: TestClient, owner_headers: Headers, make_company: Callable[..., dict]
) -> None:
    company = make_company()
    first = _create(client, owner_headers, company["id"], full_name="Jane Doe")
    resp = client.post(
        "/api/v1/contacts",
        json={"company_id": company["id"], "full_name": "jane  doe"},
        headers=owner_headers,
    )
    assert resp.status_code == 409
    assert resp.json()["existing_id"] == first["id"]


def test_same_name_different_company_is_allowed(
    client: TestClient, owner_headers: Headers, make_company: Callable[..., dict]
) -> None:
    a, b = make_company(), make_company()
    _create(client, owner_headers, a["id"], full_name="Jane Doe")
    resp = client.post(
        "/api/v1/contacts",
        json={"company_id": b["id"], "full_name": "Jane Doe"},
        headers=owner_headers,
    )
    assert resp.status_code == 201


def test_duplicate_linkedin_is_conflict(
    client: TestClient, owner_headers: Headers, make_company: Callable[..., dict]
) -> None:
    company = make_company()
    _create(
        client,
        owner_headers,
        company["id"],
        full_name="A Person",
        linkedin_url="https://www.linkedin.com/in/janedoe",
    )
    resp = client.post(
        "/api/v1/contacts",
        json={
            "company_id": company["id"],
            "full_name": "Different Name",
            "linkedin_url": "http://linkedin.com/in/JaneDoe/",
        },
        headers=owner_headers,
    )
    assert resp.status_code == 409


def test_list_filters(
    client: TestClient, owner_headers: Headers, make_company: Callable[..., dict]
) -> None:
    company = make_company()
    _create(client, owner_headers, company["id"], full_name="Boss Person", role_title="CTO")
    _create(
        client,
        owner_headers,
        company["id"],
        full_name="Rec Ruiter",
        role_title="Technical Recruiter",
        email="rec@x.com",
    )

    dms = client.get(
        f"/api/v1/contacts?company_id={company['id']}&is_decision_maker=true",
        headers=owner_headers,
    ).json()
    assert {c["full_name"] for c in dms["data"]} == {"Boss Person"}

    with_email = client.get(
        f"/api/v1/contacts?company_id={company['id']}&has_email=true", headers=owner_headers
    ).json()
    assert {c["full_name"] for c in with_email["data"]} == {"Rec Ruiter"}


def test_company_scoped_listing(
    client: TestClient, owner_headers: Headers, make_company: Callable[..., dict]
) -> None:
    a, b = make_company(), make_company()
    _create(client, owner_headers, a["id"], full_name="A One")
    _create(client, owner_headers, b["id"], full_name="B One")
    resp = client.get(f"/api/v1/companies/{a['id']}/contacts", headers=owner_headers)
    assert [c["full_name"] for c in resp.json()["data"]] == ["A One"]


def test_patch_recomputes_decision_maker(
    client: TestClient, owner_headers: Headers, make_company: Callable[..., dict]
) -> None:
    company = make_company()
    contact = _create(client, owner_headers, company["id"], role_title="Designer")
    assert contact["is_decision_maker"] is False
    patched = client.patch(
        f"/api/v1/contacts/{contact['id']}",
        json={"role_category": "engineering_manager"},
        headers=owner_headers,
    ).json()["data"]
    assert patched["is_decision_maker"] is True


def test_hard_delete_with_suppression(
    client: TestClient,
    owner_headers: Headers,
    make_company: Callable[..., dict],
    db_session: object,
) -> None:
    company = make_company()
    contact = _create(client, owner_headers, company["id"], email="target@example.com")
    resp = client.delete(f"/api/v1/contacts/{contact['id']}?suppress=true", headers=owner_headers)
    assert resp.status_code == 204
    assert client.get(f"/api/v1/contacts/{contact['id']}", headers=owner_headers).status_code == 404

    from app.domains.suppression.service import SuppressionService

    assert SuppressionService(db_session).is_suppressed("target@example.com") is True  # type: ignore[arg-type]


def test_counts_reflected_on_company(
    client: TestClient, owner_headers: Headers, make_company: Callable[..., dict]
) -> None:
    company = make_company()
    _create(client, owner_headers, company["id"], full_name="No Email")
    _create(client, owner_headers, company["id"], full_name="Has Email", email="a@b.com")
    data = client.get(f"/api/v1/companies/{company['id']}", headers=owner_headers).json()["data"]
    assert data["counts"]["contacts"] == 2
    assert data["counts"]["contacts_with_email"] == 1
