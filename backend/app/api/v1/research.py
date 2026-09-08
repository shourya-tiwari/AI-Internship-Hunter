"""Company research endpoints (API_SPEC.md section 4.2, M3).

``GET`` reads the stored research + history; ``POST`` triggers a research
``pipeline_run`` scoped to the single company (returns ``202`` + ``run_id`` like
the other stage triggers). ``409`` if research is still fresh unless ``?force=true``.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import ConflictError, NotFoundError
from app.core.responses import Envelope
from app.core.security import Principal, require_owner, require_owner_or_service
from app.domains.companies.repository import CompanyRepository
from app.domains.research.schemas import CompanyResearchRead, CompanyResearchVersionRead
from app.domains.research.service import ResearchService
from app.domains.settings.service import SettingsService
from app.integrations.llm.prompts import resolve_version
from app.pipelines.models import RunTrigger
from app.pipelines.schemas import RunTriggerResponse
from app.pipelines.service import PipelineService
from app.workers.tasks import run_research_task

router = APIRouter(prefix="/companies", tags=["research"])

DbDep = Annotated[Session, Depends(get_db)]
OwnerDep = Annotated[Principal, Depends(require_owner)]
OwnerOrServiceDep = Annotated[Principal, Depends(require_owner_or_service)]


def _require_company(session: Session, company_id: uuid.UUID) -> None:
    if CompanyRepository(session).get(company_id) is None:
        raise NotFoundError(f"no company with id {company_id}")


@router.get(
    "/{company_id}/research",
    response_model=Envelope[CompanyResearchRead] | Envelope[list[CompanyResearchVersionRead]],
)
def get_company_research(
    company_id: uuid.UUID,
    _: OwnerDep,
    session: DbDep,
    history: bool = Query(
        False, description="Return the version history instead of the current row"
    ),
) -> Envelope[CompanyResearchRead] | Envelope[list[CompanyResearchVersionRead]]:
    _require_company(session, company_id)
    service = ResearchService(session)
    if history:
        return Envelope(data=service.list_history(company_id))
    return Envelope(data=service.get_current(company_id))


@router.post(
    "/{company_id}/research",
    response_model=Envelope[RunTriggerResponse],
    status_code=status.HTTP_202_ACCEPTED,
)
def trigger_company_research(
    company_id: uuid.UUID,
    principal: OwnerOrServiceDep,
    session: DbDep,
    force: bool = Query(False, description="Re-research even if the current record is fresh"),
) -> Envelope[RunTriggerResponse]:
    _require_company(session, company_id)

    settings_map = SettingsService(session).get_effective_map()
    stale_days = int(settings_map.get("ai.research_stale_days", 30))
    prompt_version = resolve_version("research", settings_map.get("ai.prompt_versions", {}))
    if not force and ResearchService(session).is_fresh(
        company_id, stale_days=stale_days, prompt_version=prompt_version
    ):
        raise ConflictError(
            "research for this company is still fresh; pass ?force=true to regenerate",
            extra={"resource": "company_research", "existing_id": str(company_id)},
        )

    trigger = RunTrigger.N8N if principal.scope == "service" else RunTrigger.UI
    run = PipelineService(session).create_run("research", trigger=trigger, correlation_id=None)
    session.commit()
    run_research_task.delay(str(run.id), [str(company_id)], force, None)
    return Envelope(data=RunTriggerResponse(run_id=run.id, kind=run.kind, status=run.status))
