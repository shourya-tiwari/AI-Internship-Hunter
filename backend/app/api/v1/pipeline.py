"""Pipeline control endpoints (API_SPEC.md section 4.11).

Called by n8n (service token) to run stages and poll their status, and by the UI
(owner) to trigger runs manually and manage discovery providers.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.pagination import PageParams, list_envelope
from app.core.responses import Envelope, ListEnvelope
from app.core.security import Principal, require_owner, require_owner_or_service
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


@router.post(
    "/stages/discovery:run",
    response_model=Envelope[RunTriggerResponse],
    status_code=status.HTTP_202_ACCEPTED,
)
def run_discovery_stage(
    payload: RunStageRequest, principal: OwnerOrServiceDep, session: DbDep
) -> Envelope[RunTriggerResponse]:
    trigger = RunTrigger.N8N if principal.scope == "service" else RunTrigger.UI
    run = PipelineService(session).create_run(
        "discovery", trigger=trigger, correlation_id=payload.correlation_id
    )
    session.commit()  # the worker must be able to see the row immediately
    run_discovery_task.delay(str(run.id), payload.provider_keys, payload.correlation_id)
    return Envelope(data=RunTriggerResponse(run_id=run.id, kind=run.kind, status=run.status))


@router.post(
    "/stages/research:run",
    response_model=Envelope[RunTriggerResponse],
    status_code=status.HTTP_202_ACCEPTED,
)
def run_research_stage(
    payload: RunStageRequest, principal: OwnerOrServiceDep, session: DbDep
) -> Envelope[RunTriggerResponse]:
    trigger = RunTrigger.N8N if principal.scope == "service" else RunTrigger.UI
    run = PipelineService(session).create_run(
        "research", trigger=trigger, correlation_id=payload.correlation_id
    )
    session.commit()
    run_research_task.delay(str(run.id), payload.company_ids, payload.force, payload.correlation_id)
    return Envelope(data=RunTriggerResponse(run_id=run.id, kind=run.kind, status=run.status))


@router.post(
    "/stages/contact-discovery:run",
    response_model=Envelope[RunTriggerResponse],
    status_code=status.HTTP_202_ACCEPTED,
)
def run_contact_discovery_stage(
    payload: RunStageRequest, principal: OwnerOrServiceDep, session: DbDep
) -> Envelope[RunTriggerResponse]:
    trigger = RunTrigger.N8N if principal.scope == "service" else RunTrigger.UI
    run = PipelineService(session).create_run(
        "contact-discovery", trigger=trigger, correlation_id=payload.correlation_id
    )
    session.commit()
    run_contact_discovery_task.delay(
        str(run.id), payload.company_ids, payload.force, payload.correlation_id
    )
    return Envelope(data=RunTriggerResponse(run_id=run.id, kind=run.kind, status=run.status))


@router.post(
    "/stages/outreach-gen:run",
    response_model=Envelope[RunTriggerResponse],
    status_code=status.HTTP_202_ACCEPTED,
)
def run_outreach_gen_stage(
    payload: RunStageRequest, principal: OwnerOrServiceDep, session: DbDep
) -> Envelope[RunTriggerResponse]:
    trigger = RunTrigger.N8N if principal.scope == "service" else RunTrigger.UI
    run = PipelineService(session).create_run(
        "outreach-gen", trigger=trigger, correlation_id=payload.correlation_id
    )
    session.commit()
    run_outreach_gen_task.delay(
        str(run.id), payload.company_ids, payload.force, payload.correlation_id
    )
    return Envelope(data=RunTriggerResponse(run_id=run.id, kind=run.kind, status=run.status))


@router.post(
    "/stages/reply-scan:run",
    response_model=Envelope[RunTriggerResponse],
    status_code=status.HTTP_202_ACCEPTED,
)
def run_reply_scan_stage(
    payload: RunStageRequest, principal: OwnerOrServiceDep, session: DbDep
) -> Envelope[RunTriggerResponse]:
    trigger = RunTrigger.N8N if principal.scope == "service" else RunTrigger.UI
    run = PipelineService(session).create_run(
        "reply-scan", trigger=trigger, correlation_id=payload.correlation_id
    )
    session.commit()
    run_reply_scan_task.delay(str(run.id), payload.correlation_id)
    return Envelope(data=RunTriggerResponse(run_id=run.id, kind=run.kind, status=run.status))


@router.post(
    "/stages/followups:run",
    response_model=Envelope[RunTriggerResponse],
    status_code=status.HTTP_202_ACCEPTED,
)
def run_followups_stage(
    payload: RunStageRequest, principal: OwnerOrServiceDep, session: DbDep
) -> Envelope[RunTriggerResponse]:
    trigger = RunTrigger.N8N if principal.scope == "service" else RunTrigger.UI
    run = PipelineService(session).create_run(
        "followups", trigger=trigger, correlation_id=payload.correlation_id
    )
    session.commit()
    run_followups_task.delay(str(run.id), payload.correlation_id)
    return Envelope(data=RunTriggerResponse(run_id=run.id, kind=run.kind, status=run.status))


@router.post(
    "/stages/daily-report:run",
    response_model=Envelope[RunTriggerResponse],
    status_code=status.HTTP_202_ACCEPTED,
)
def run_daily_report_stage(
    payload: RunStageRequest, principal: OwnerOrServiceDep, session: DbDep
) -> Envelope[RunTriggerResponse]:
    """Generate the daily (or weekly/monthly via ``params.kinds``) summary report (M10)."""
    trigger = RunTrigger.N8N if principal.scope == "service" else RunTrigger.UI
    run = PipelineService(session).create_run(
        "daily-report", trigger=trigger, correlation_id=payload.correlation_id
    )
    session.commit()
    run_reporting_task.delay(str(run.id), payload.report_kinds, payload.correlation_id)
    return Envelope(data=RunTriggerResponse(run_id=run.id, kind=run.kind, status=run.status))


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
