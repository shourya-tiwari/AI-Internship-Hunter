"""Integration tests for the operator dashboard + activity timeline + reports (M10)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.events import INTERNSHIP_DISCOVERED, POSITIVE_REPLY, DomainEvent, publish
from app.domains.analytics.activity import query_timeline, record_activity
from app.domains.analytics.models import ActivityEntry, Report
from app.pipelines.base import new_run
from app.pipelines.models import RunTrigger
from app.pipelines.reporting import REPORTING_KIND, generate_report, run_reporting


def _seed_activity(session: Session) -> None:
    for name, title in [
        (INTERNSHIP_DISCOVERED, "Internship at Aurora Labs"),
        (INTERNSHIP_DISCOVERED, "Internship at Beacon AI"),
        (POSITIVE_REPLY, "Positive reply from Aurora Labs"),
    ]:
        record_activity(
            DomainEvent(name=name, title=title, summary="", entity_type="company"),
            session,
        )
    session.flush()


def test_dashboard_summary_shape(client, owner_headers: dict[str, str]) -> None:
    resp = client.get("/api/v1/dashboard/summary", headers=owner_headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    for key in (
        "pipeline",
        "companies",
        "contacts",
        "outreach",
        "emails",
        "replies",
        "rates",
        "sending",
        "notifications",
    ):
        assert key in data
    assert set(data["rates"]) == {"positive_reply_rate", "reply_rate", "bounce_rate"}


def test_funnel_is_ordered_with_conversions(client, owner_headers: dict[str, str]) -> None:
    resp = client.get("/api/v1/analytics/funnel", headers=owner_headers)
    assert resp.status_code == 200
    stages = resp.json()["data"]
    assert [s["stage"] for s in stages][:3] == ["discovered", "researched", "contacts_found"]
    assert stages[0]["conversion_from_prev"] is None


def test_activity_timeline_search(
    client, owner_headers: dict[str, str], db_session: Session
) -> None:
    _seed_activity(db_session)

    all_rows = query_timeline(db_session, limit=10)
    assert len(all_rows["data"]) == 3

    hits = query_timeline(db_session, q="aurora", limit=10)
    assert len(hits["data"]) == 2
    assert all("aurora" in r["title"].lower() for r in hits["data"])

    typed = query_timeline(db_session, types=[POSITIVE_REPLY], limit=10)
    assert len(typed["data"]) == 1


def test_activity_timeline_cursor_pagination(
    client, owner_headers: dict[str, str], db_session: Session
) -> None:
    for i in range(5):
        record_activity(
            DomainEvent(name=INTERNSHIP_DISCOVERED, title=f"Internship {i}"), db_session
        )
    db_session.flush()

    page1 = query_timeline(db_session, limit=2)
    assert len(page1["data"]) == 2 and page1["next_cursor"]
    page2 = query_timeline(db_session, cursor=page1["next_cursor"], limit=2)
    assert len(page2["data"]) == 2
    ids = {r["id"] for r in page1["data"]} | {r["id"] for r in page2["data"]}
    assert len(ids) == 4


def test_timeline_endpoint(client, owner_headers: dict[str, str], db_session: Session) -> None:
    _seed_activity(db_session)
    resp = client.get("/api/v1/analytics/timeline", params={"q": "beacon"}, headers=owner_headers)
    assert resp.status_code == 200
    assert len(resp.json()["data"]["data"]) == 1


def test_report_generation_is_idempotent(db_session: Session) -> None:
    first = generate_report(db_session, "daily")
    second = generate_report(db_session, "daily")
    assert first.id == second.id
    rows = db_session.scalars(select(Report).where(Report.kind == "daily")).all()
    assert len(rows) == 1
    assert first.rendered_md.startswith("# Daily report")


def test_run_reporting_stage_writes_a_report(db_session: Session) -> None:
    run = new_run(db_session, kind=REPORTING_KIND, trigger=RunTrigger.CLI.value)
    stats = run_reporting(db_session, run, kinds=["daily", "weekly"])
    assert len(stats["generated"]) == 2
    kinds = {r.kind for r in db_session.scalars(select(Report)).all()}
    assert kinds == {"daily", "weekly"}


def test_report_endpoint_404_when_absent(client, owner_headers: dict[str, str]) -> None:
    resp = client.get("/api/v1/reports/daily", headers=owner_headers)
    assert resp.status_code == 404


def test_csv_export(client, owner_headers: dict[str, str], make_company) -> None:
    make_company(name="Exportable Co")
    resp = client.get(
        "/api/v1/analytics/export", params={"dataset": "companies"}, headers=owner_headers
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    body = resp.text.splitlines()
    assert body[0].startswith("id,name,domain")
    assert any("Exportable Co" in line for line in body[1:])


def test_csv_export_rejects_unknown_dataset(client, owner_headers: dict[str, str]) -> None:
    resp = client.get("/api/v1/analytics/export", params={"dataset": "nope"}, headers=owner_headers)
    assert resp.status_code == 422


def test_event_types_endpoint(client, owner_headers: dict[str, str]) -> None:
    resp = client.get("/api/v1/analytics/events", headers=owner_headers)
    assert resp.status_code == 200
    assert INTERNSHIP_DISCOVERED in resp.json()["data"]


def test_activity_series_endpoint(
    client, owner_headers: dict[str, str], db_session: Session
) -> None:
    _seed_activity(db_session)
    resp = client.get(
        "/api/v1/analytics/activity",
        params={"granularity": "day", "buckets": 7},
        headers=owner_headers,
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["granularity"] == "day"
    assert "companies" in data and "emails_sent" in data


def test_wiring_records_activity_and_notification_on_publish(
    client, owner_headers: dict[str, str], db_session: Session
) -> None:
    """The app factory registers both event-bus consumers (ADR-031/032)."""
    publish(
        DomainEvent(
            name=POSITIVE_REPLY,
            title="Positive reply from Wiring Co",
            entity_type="thread",
            entity_id="w1",
            payload={"dedup": "reply:wiring1"},
        ),
        db_session,
    )
    db_session.flush()
    acts = db_session.scalars(
        select(ActivityEntry).where(ActivityEntry.type == POSITIVE_REPLY)
    ).all()
    assert any(a.title == "Positive reply from Wiring Co" for a in acts)
