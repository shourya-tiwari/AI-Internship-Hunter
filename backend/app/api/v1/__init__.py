"""v1 API router aggregation.

Domain routers are defined in their domain packages and mounted here. Non-domain
endpoints (health, meta) live in this package.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import health, meta
from app.domains.profile.router import router as profile_router
from app.domains.settings.router import router as settings_router

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(meta.router)
api_router.include_router(profile_router)
api_router.include_router(settings_router)
