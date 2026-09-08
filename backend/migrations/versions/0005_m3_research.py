"""m3: llm_calls + company_research + company_research_versions

Revision ID: 0005_m3_research
Revises: 0004_pipeline_runs
Create Date: 2026-09-09

See DATABASE.md sections 3 and 7. Research sections are jsonb (shape evolves with
prompts); ``llm_calls.cache_key`` is the unique response-cache key (ADR-010).
"""

from __future__ import annotations

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_m3_research"
down_revision: str | None = "0004_pipeline_runs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SECTIONS = (
    "overview",
    "technical",
    "hiring_intel",
    "business_intel",
    "candidate_fit",
    "why_this_company",
)

# M3 adds these AI knobs (mirrors app.domains.settings.defaults). New keys are
# inserted; ``ai.model_routing`` is only rewritten if the operator has not
# customised it away from the 0002 seed.
_OLD_MODEL_ROUTING = {
    "research": "openai:gpt-4o",
    "score": "openai:gpt-4o-mini",
    "classify": "openai:gpt-4o-mini",
}
_NEW_MODEL_ROUTING = {
    "research": "openai:gpt-4o",
    "why_company": "openai:gpt-4o-mini",
    "score": "openai:gpt-4o-mini",
    "classify": "openai:gpt-4o-mini",
}
_NEW_AI_SETTINGS: dict[str, object] = {
    "ai.model_fallback": {
        "research": "openrouter:openai/gpt-4o",
        "why_company": "openrouter:openai/gpt-4o-mini",
    },
    "ai.model_prices": {},
    "ai.max_retries": 2,
    "ai.research_stale_days": 30,
    "ai.research_batch_limit": 25,
    "ai.news_lookup_enabled": True,
}


def _seed_ai_settings() -> None:
    bind = op.get_bind()
    insert = sa.text(
        "INSERT INTO settings (key, value, updated_by) "
        "VALUES (:key, CAST(:value AS jsonb), 'system') "
        "ON CONFLICT (key) DO NOTHING"
    )
    for key, value in _NEW_AI_SETTINGS.items():
        bind.execute(insert, {"key": key, "value": json.dumps(value)})
    bind.execute(
        sa.text(
            "UPDATE settings SET value = CAST(:new AS jsonb), updated_by = 'system' "
            "WHERE key = 'ai.model_routing' AND value = CAST(:old AS jsonb)"
        ),
        {"new": json.dumps(_NEW_MODEL_ROUTING), "old": json.dumps(_OLD_MODEL_ROUTING)},
    )


def _unseed_ai_settings() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("DELETE FROM settings WHERE key IN :keys").bindparams(
            sa.bindparam("keys", value=tuple(_NEW_AI_SETTINGS), expanding=True)
        )
    )
    bind.execute(
        sa.text(
            "UPDATE settings SET value = CAST(:old AS jsonb), updated_by = 'system' "
            "WHERE key = 'ai.model_routing' AND value = CAST(:new AS jsonb)"
        ),
        {"new": json.dumps(_NEW_MODEL_ROUTING), "old": json.dumps(_OLD_MODEL_ROUTING)},
    )


def _section_columns() -> list[sa.Column]:
    cols = [
        sa.Column(
            name,
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        )
        for name in _SECTIONS
    ]
    cols.append(
        sa.Column(
            "sources",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        )
    )
    return cols


def upgrade() -> None:
    op.create_table(
        "llm_calls",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        sa.Column("cache_key", sa.Text(), nullable=False),
        sa.Column("company_id", sa.UUID(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column(
            "cost_usd",
            sa.Numeric(precision=10, scale=4),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("response", postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('ok', 'repaired', 'failed')", name=op.f("ck_llm_calls_status")
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
            name=op.f("fk_llm_calls_company_id_companies"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_llm_calls")),
        sa.UniqueConstraint("cache_key", name=op.f("uq_llm_calls_cache_key")),
    )
    op.create_index("ix_llm_calls_company_id", "llm_calls", ["company_id"])
    op.create_index("ix_llm_calls_purpose_created_at", "llm_calls", ["purpose", "created_at"])

    op.create_table(
        "company_research",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("company_id", sa.UUID(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        *_section_columns(),
        sa.Column("tokens_used", sa.Integer(), nullable=True),
        sa.Column("cost_usd", sa.Numeric(precision=10, scale=4), nullable=True),
        sa.Column("confidence", sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
            name=op.f("fk_company_research_company_id_companies"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_company_research")),
        sa.UniqueConstraint("company_id", name=op.f("uq_company_research_company_id")),
    )
    op.create_index(
        "ix_company_research_generated_at", "company_research", ["generated_at"]
    )
    op.create_index(
        "ix_company_research_technical_gin",
        "company_research",
        ["technical"],
        postgresql_using="gin",
        postgresql_ops={"technical": "jsonb_path_ops"},
    )

    op.create_table(
        "company_research_versions",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("company_id", sa.UUID(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        *_section_columns(),
        sa.Column("tokens_used", sa.Integer(), nullable=True),
        sa.Column("cost_usd", sa.Numeric(precision=10, scale=4), nullable=True),
        sa.Column("confidence", sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "superseded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
            name=op.f("fk_company_research_versions_company_id_companies"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_company_research_versions")),
    )
    op.create_index(
        "ix_company_research_versions_company_id_generated_at",
        "company_research_versions",
        ["company_id", sa.literal_column("generated_at DESC")],
    )

    _seed_ai_settings()


def downgrade() -> None:
    _unseed_ai_settings()
    op.drop_index(
        "ix_company_research_versions_company_id_generated_at",
        table_name="company_research_versions",
    )
    op.drop_table("company_research_versions")
    op.drop_index("ix_company_research_technical_gin", table_name="company_research")
    op.drop_index("ix_company_research_generated_at", table_name="company_research")
    op.drop_table("company_research")
    op.drop_index("ix_llm_calls_purpose_created_at", table_name="llm_calls")
    op.drop_index("ix_llm_calls_company_id", table_name="llm_calls")
    op.drop_table("llm_calls")
