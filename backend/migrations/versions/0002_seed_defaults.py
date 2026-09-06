"""seed: empty profile singleton + default runtime settings

Revision ID: 0002_seed_defaults
Revises: 0001_baseline
Create Date: 2026-09-06

The settings values mirror ``app.domains.settings.defaults.DEFAULT_SETTINGS``. Keep the
two in sync when either changes (there is a test that asserts this).
"""

from __future__ import annotations

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_seed_defaults"
down_revision: str | None = "0001_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Mirror of DEFAULT_SETTINGS - inlined so the migration never imports app code.
_DEFAULT_SETTINGS: dict[str, object] = {
    "sending.default_mode": "manual",
    "sending.daily_cap": 20,
    "sending.hourly_cap": 5,
    "sending.per_company_cooldown_days": 7,
    "sending.window": {"start": "09:00", "end": "18:00", "timezone": "Asia/Kolkata"},
    "sending.min_gap_seconds": 900,
    "sending.max_gap_seconds": 7200,
    "sending.warmup": {"enabled": True, "start_cap": 5, "step": 5, "every_days": 2},
    "sending.global_paused": False,
    "sending.bounce_rate_pause_threshold": 0.08,
    "followups.enabled": True,
    "followups.max": 2,
    "followups.gap_days_1": 3,
    "followups.gap_days_2": 5,
    "providers.enabled": ["greenhouse", "lever", "ashby", "yc"],
    "providers.config": {},
    "ai.monthly_budget_usd": 20,
    "ai.personalization_threshold": 70,
    "ai.prompt_versions": {},
    "ai.model_routing": {
        "research": "openai:gpt-4o",
        "score": "openai:gpt-4o-mini",
        "classify": "openai:gpt-4o-mini",
    },
    "scoring.weights": {
        "ai_domain_match": 0.30,
        "has_internship_role": 0.25,
        "hiring_recency": 0.15,
        "small_team": 0.10,
        "stack_match": 0.10,
        "location_fit": 0.10,
    },
    "notifications.routes": {},
}


def upgrade() -> None:
    bind = op.get_bind()

    bind.execute(
        sa.text(
            "INSERT INTO profile (id) VALUES (TRUE) ON CONFLICT (id) DO NOTHING"
        )
    )

    stmt = sa.text(
        "INSERT INTO settings (key, value, updated_by) "
        "VALUES (:key, CAST(:value AS jsonb), 'system') "
        "ON CONFLICT (key) DO NOTHING"
    )
    for key, value in _DEFAULT_SETTINGS.items():
        bind.execute(stmt, {"key": key, "value": json.dumps(value)})


def downgrade() -> None:
    bind = op.get_bind()
    keys = tuple(_DEFAULT_SETTINGS)
    bind.execute(
        sa.text("DELETE FROM settings WHERE key IN :keys").bindparams(
            sa.bindparam("keys", value=keys, expanding=True)
        )
    )
    bind.execute(sa.text("DELETE FROM profile WHERE id IS TRUE"))
