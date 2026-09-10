"""v1 API router aggregation.

Domain routers are defined in their domain packages and mounted here. Non-domain
endpoints (health, meta) live in this package.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    analytics,
    email_queue,
    gmail,
    health,
    meta,
    outreach,
    pipeline,
    research,
    threads,
)
from app.api.v1 import contacts as contacts_pipeline
from app.domains.analytics.router import router as dashboard_router
from app.domains.companies.router import router as companies_router
from app.domains.contacts.router import router as contacts_router
from app.domains.jobs.router import router as jobs_router
from app.domains.notifications.router import router as notifications_router
from app.domains.ops.router import router as ops_router
from app.domains.profile.router import router as profile_router
from app.domains.settings.router import router as settings_router

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(meta.router)
api_router.include_router(profile_router)
api_router.include_router(settings_router)
api_router.include_router(companies_router)
api_router.include_router(contacts_router)
api_router.include_router(contacts_pipeline.router)
api_router.include_router(jobs_router)
api_router.include_router(research.router)
api_router.include_router(outreach.router)
api_router.include_router(pipeline.router)
api_router.include_router(analytics.router)
api_router.include_router(email_queue.router)
api_router.include_router(gmail.router)
api_router.include_router(threads.router)
api_router.include_router(notifications_router)
api_router.include_router(dashboard_router)
api_router.include_router(ops_router)
