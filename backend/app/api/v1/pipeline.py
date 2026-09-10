"""Pipeline control endpoints (API_SPEC.md section 4.11).

Called by n8n (service token) to run stages and poll their status, and by the UI
(owner) to trigger runs manually and manage discovery providers.

Every ``POST /stages/{stage}:run`` honours an optional ``Idempotency-Key`` header
(M11): a repeated key on the same route replays the original ``202`` response
without re-triggering the work. The key is persisted in the same transaction that
creates the ``pipeline_runs`` row.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.pagination import PageParams, list_envelope
from app.core.responses import Envelope, ListEnvelope
from app.core.security import Principal, require_owner, require_owner_or_service
from app.domains.ops.idempotency import IdempotencyService
from app.pipelines.models import RunTrigger
from app.pipelines.repository import RunFilters
from app.pipelines.schemas import (
    PipelineRunRead,
    ProviderInfo,
    ProviderPatch,
    RunStageRequest,
    RunTriggerResponse,
)
from app.pipelines.service import PipelineService
from app.workers.tasks import (
    run_contact_discovery_task,
    run_discovery_task,
    run_followups_task,
    run_outreach_gen_task,
    run_reply_scan_task,
    run_reporting_task,
    run_research_task,
)

router = APIRouter(prefix="/pipeline", tags=["pipeline"])

DbDep = Annotated[Session, Depends(get_db)]
OwnerDep = Annotated[Principal, Depends(require_owner)]
OwnerOrServiceDep = Annotated[Principal, Depends(require_owner_or_service)]
IdempotencyKeyDep = Annotated[str | None, Header(alias="Idempotency-Key")]


def _trigger(
    *,
    stage: str,
    path: str,
    session: Session,
    principal: Principal,
    payload: RunStageRequest,
    idempotency_key: str | None,
    dispatch: Callable[[str], None],
) -> Envelope[RunTriggerResponse]:
    idem = IdempotencyService(session)
    cached = idem.lookup(idempotency_key, "POST", path)
    if cached is not None:
        return Envelope[RunTriggerResponse].model_validate(cached.body)

    trigger = RunTrigger.N8N if principal.scope == "service" else RunTrigger.UI
    run = PipelineService(session).create_run(
        stage, trigger=trigger, correlation_id=payload.correlation_id
    )
    envelope: Envelope[RunTriggerResponse] = Envelope(
        data=RunTriggerResponse(run_id=run.id, kind=run.kind, status=run.status)
    )
    idem.store(
        idempotency_key,
        "POST",
        path,
        status_code=status.HTTP_202_ACCEPTED,
        body=envelope.model_dump(mode="json"),
    )
    session.commit()  # the worker must be able to see the row immediately
    dispatch(str(run.id))
    return envelope


@router.post(
    "/stages/discovery:run",
    response_model=Envelope[RunTriggerResponse],
    status_code=status.HTTP_202_ACCEPTED,
)
def run_discovery_stage(
    payload: RunStageRequest,
    principal: OwnerOrServiceDep,
    session: DbDep,
    idempotency_key: IdempotencyKeyDep = None,
) -> Envelope[RunTriggerResponse]:
    return _trigger(
        stage="discovery",
        path="/api/v1/pipeline/stages/discovery:run",
        session=session,
        principal=principal,
        payload=payload,
        idempotency_key=idempotency_key,
        dispatch=lambda rid: run_discovery_task.delay(
            rid, payload.provider_keys, payload.correlation_id
        ),
    )


@router.post(
    "/stages/research:run",
    response_model=Envelope[RunTriggerResponse],
    status_code=status.HTTP_202_ACCEPTED,
)
def run_research_stage(
    payload: RunStageRequest,
    principal: OwnerOrServiceDep,
    session: DbDep,
    idempotency_key: IdempotencyKeyDep = None,
) -> Envelope[RunTriggerResponse]:
    return _trigger(
        stage="research",
        path="/api/v1/pipeline/stages/research:run",
        session=session,
        principal=principal,
        payload=payload,
        idempotency_key=idempotency_key,
        dispatch=lambda rid: run_research_task.delay(
            rid, payload.company_ids, payload.force, payload.correlation_id
        ),
    )


@router.post(
    "/stages/contact-discovery:run",
    response_model=Envelope[RunTriggerResponse],
    status_code=status.HTTP_202_ACCEPTED,
)
def run_contact_discovery_stage(
    payload: RunStageRequest,
    principal: OwnerOrServiceDep,
    session: DbDep,
    idempotency_key: IdempotencyKeyDep = None,
) -> Envelope[RunTriggerResponse]:
    return _trigger(
        stage="contact-discovery",
        path="/api/v1/pipeline/stages/contact-discovery:run",
        session=session,
        principal=principal,
        payload=payload,
        idempotency_key=idempotency_key,
        dispatch=lambda rid: run_contact_discovery_task.delay(
            rid, payload.company_ids, payload.force, payload.correlation_id
        ),
    )


@router.post(
    "/stages/outreach-gen:run",
    response_model=Envelope[RunTriggerResponse],
    status_code=status.HTTP_202_ACCEPTED,
)
def run_outreach_gen_stage(
    payload: RunStageRequest,
    principal: OwnerOrServiceDep,
    session: DbDep,
    idempotency_key: IdempotencyKeyDep = None,
) -> Envelope[RunTriggerResponse]:
    return _trigger(
        stage="outreach-gen",
        path="/api/v1/pipeline/stages/outreach-gen:run",
        session=session,
        principal=principal,
        payload=payload,
        idempotency_key=idempotency_key,
        dispatch=lambda rid: run_outreach_gen_task.delay(
            rid, payload.company_ids, payload.force, payload.correlation_id
        ),
    )


@router.post(
    "/stages/reply-scan:run",
    response_model=Envelope[RunTriggerResponse],
    status_code=status.HTTP_202_ACCEPTED,
)
def run_reply_scan_stage(
    payload: RunStageRequest,
    principal: OwnerOrServiceDep,
    session: DbDep,
    idempotency_key: IdempotencyKeyDep = None,
) -> Envelope[RunTriggerResponse]:
    return _trigger(
        stage="reply-scan",
        path="/api/v1/pipeline/stages/reply-scan:run",
        session=session,
        principal=principal,
        payload=payload,
        idempotency_key=idempotency_key,
        dispatch=lambda rid: run_reply_scan_task.delay(rid, payload.correlation_id),
    )


@router.post(
    "/stages/followups:run",
    response_model=Envelope[RunTriggerResponse],
    status_code=status.HTTP_202_ACCEPTED,
)
def run_followups_stage(
    payload: RunStageRequest,
    principal: OwnerOrServiceDep,
    session: DbDep,
    idempotency_key: IdempotencyKeyDep = None,
) -> Envelope[RunTriggerResponse]:
    return _trigger(
        stage="followups",
        path="/api/v1/pipeline/stages/followups:run",
        session=session,
        principal=principal,
        payload=payload,
        idempotency_key=idempotency_key,
        dispatch=lambda rid: run_followups_task.delay(rid, payload.correlation_id),
    )


@router.post(
    "/stages/daily-report:run",
    response_model=Envelope[RunTriggerResponse],
    status_code=status.HTTP_202_ACCEPTED,
)
def run_daily_report_stage(
    payload: RunStageRequest,
    principal: OwnerOrServiceDep,
    session: DbDep,
    idempotency_key: IdempotencyKeyDep = None,
) -> Envelope[RunTriggerResponse]:
    """Generate the daily (or weekly/monthly via ``params.kinds``) summary report (M10)."""
    return _trigger(
        stage="daily-report",
        path="/api/v1/pipeline/stages/daily-report:run",
        session=session,
        principal=principal,
        payload=payload,
        idempotency_key=idempotency_key,
        dispatch=lambda rid: run_reporting_task.delay(
            rid, payload.report_kinds, payload.correlation_id
        ),
    )


@router.post(
    "/stages/retention:run",
    response_model=Envelope[RunTriggerResponse],
    status_code=status.HTTP_202_ACCEPTED,
)
def run_retention_stage(
    payload: RunStageRequest,
    principal: OwnerOrServiceDep,
    session: DbDep,
    idempotency_key: IdempotencyKeyDep = None,
) -> Envelope[RunTriggerResponse]:
    """Purge stale activity_log / llm_calls / raw payloads and unengaged contacts (M11)."""
    from app.workers.tasks import run_retention_task

    return _trigger(
        stage="retention",
        path="/api/v1/pipeline/stages/retention:run",
        session=session,
        principal=principal,
        payload=payload,
        idempotency_key=idempotency_key,
        dispatch=lambda rid: run_retention_task.delay(
            rid, bool(payload.params.get("dry_run")), payload.correlation_id
        ),
    )


@router.get("/runs", response_model=ListEnvelope[PipelineRunRead])
def list_runs(
    _: OwnerDep,
    session: DbDep,
    params: Annotated[PageParams, Depends(PageParams.as_dependency)],
    kind: str | None = Query(None),
    status_: str | None = Query(None, alias="status"),
    started_after: datetime | None = Query(None),
) -> ListEnvelope[PipelineRunRead]:
    items, meta = PipelineService(session).list_runs(
        RunFilters(kind=kind, status=status_, started_after=started_after), params
    )
    return list_envelope(items, meta)


@router.get("/runs/{run_id}", response_model=Envelope[PipelineRunRead])
def get_run(run_id: uuid.UUID, _: OwnerOrServiceDep, session: DbDep) -> Envelope[PipelineRunRead]:
    return Envelope(data=PipelineService(session).get_run(run_id))


@router.post("/runs/{run_id}/cancel", response_model=Envelope[PipelineRunRead])
def cancel_run(run_id: uuid.UUID, _: OwnerDep, session: DbDep) -> Envelope[PipelineRunRead]:
    return Envelope(data=PipelineService(session).cancel_run(run_id))


@router.get("/providers", response_model=Envelope[list[ProviderInfo]])
def list_providers(_: OwnerDep, session: DbDep) -> Envelope[list[ProviderInfo]]:
    return Envelope(data=PipelineService(session).list_providers())


@router.patch("/providers/{key}", response_model=Envelope[ProviderInfo])
def patch_provider(
    key: str, patch: ProviderPatch, _: OwnerDep, session: DbDep
) -> Envelope[ProviderInfo]:
    return Envelope(data=PipelineService(session).patch_provider(key, patch))
