"""m5: resumes + outreach_messages

Revision ID: 0007_m5_outreach
Revises: 0006_m4_contacts_enrichment
Create Date: 2026-09-09

See DATABASE.md section 4. Content only - the ``email_queue`` delivery table lands
in M6. ``type`` / ``status`` are text + CHECK (the vocab may still evolve).
Idempotently seeds the new ``outreach.*`` settings (mirrors
``app.domains.settings.defaults``).
"""

from __future__ import annotations

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_m5_outreach"
down_revision: str | None = "0006_m4_contacts_enrichment"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TYPE_SQL = "'cold_email', 'linkedin_request', 'follow_up_1', 'follow_up_2', 'reply_draft'"
_STATUS_SQL = "'draft', 'approved', 'rejected', 'superseded', 'sent'"

_NEW_SETTINGS: dict[str, object] = {
    "outreach.enabled_types": [
        "cold_email",
        "linkedin_request",
        "follow_up_1",
        "follow_up_2",
    ],
    "outreach.batch_limit": 15,
    "outreach.regenerate_on_low_score": True,
}

# M5 adds outreach purposes to the model-routing maps. These are merged into
# whatever the operator currently has (missing keys only) so a customised routing
# map is preserved.
_ROUTING_ADDITIONS = {
    "outreach_cold": "openai:gpt-4o",
    "outreach_linkedin": "openai:gpt-4o-mini",
    "outreach_followup": "openai:gpt-4o-mini",
    "personalization_score": "openai:gpt-4o-mini",
}
_FALLBACK_ADDITIONS = {
    "outreach_cold": "openrouter:openai/gpt-4o",
    "personalization_score": "openrouter:openai/gpt-4o-mini",
}


def _merge_routing_key(key: str, additions: dict[str, str]) -> None:
    bind = op.get_bind()
    row = bind.execute(
        sa.text("SELECT value FROM settings WHERE key = :k"), {"k": key}
    ).scalar()
    current = dict(row) if isinstance(row, dict) else {}
    changed = False
    for purpose, spec in additions.items():
        if purpose not in current:
            current[purpose] = spec
            changed = True
    if changed:
        bind.execute(
            sa.text(
                "INSERT INTO settings (key, value, updated_by) "
                "VALUES (:k, CAST(:v AS jsonb), 'system') "
                "ON CONFLICT (key) DO UPDATE SET value = CAST(:v AS jsonb), updated_by = 'system'"
            ),
            {"k": key, "v": json.dumps(current)},
        )


def _unmerge_routing_key(key: str, additions: dict[str, str]) -> None:
    bind = op.get_bind()
    row = bind.execute(
        sa.text("SELECT value FROM settings WHERE key = :k"), {"k": key}
    ).scalar()
    if not isinstance(row, dict):
        return
    current = {k: v for k, v in row.items() if k not in additions}
    bind.execute(
        sa.text("UPDATE settings SET value = CAST(:v AS jsonb) WHERE key = :k"),
        {"k": key, "v": json.dumps(current)},
    )


def upgrade() -> None:
    op.create_table(
        "resumes",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("storage_path", sa.Text(), nullable=False),
        sa.Column("file_name", sa.Text(), nullable=False),
        sa.Column("content_type", sa.Text(), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=True),
        sa.Column(
            "tags",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resumes")),
        sa.UniqueConstraint("key", name=op.f("uq_resumes_key")),
    )
    op.create_index(
        "uq_resumes_default",
        "resumes",
        [sa.text("is_default")],
        unique=True,
        postgresql_where=sa.text("is_default"),
    )

    op.create_table(
        "outreach_messages",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("company_id", sa.UUID(), nullable=False),
        sa.Column("contact_id", sa.UUID(), nullable=True),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("parent_message_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'draft'"), nullable=False),
        sa.Column("subject", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("resume_id", sa.UUID(), nullable=True),
        sa.Column("personalization_score", sa.Integer(), nullable=True),
        sa.Column(
            "score_breakdown",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "generations",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("needs_review", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("prompt_version", sa.Text(), nullable=True),
        sa.Column(
            "edited_by_user", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("reject_reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(f"type IN ({_TYPE_SQL})", name=op.f("ck_outreach_messages_type")),
        sa.CheckConstraint(
            "channel IN ('email', 'linkedin')", name=op.f("ck_outreach_messages_channel")
        ),
        sa.CheckConstraint(
            f"status IN ({_STATUS_SQL})", name=op.f("ck_outreach_messages_status")
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
            name=op.f("fk_outreach_messages_company_id_companies"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["contact_id"],
            ["contacts.id"],
            name=op.f("fk_outreach_messages_contact_id_contacts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parent_message_id"],
            ["outreach_messages.id"],
            name=op.f("fk_outreach_messages_parent_message_id_outreach_messages"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["resume_id"],
            ["resumes.id"],
            name=op.f("fk_outreach_messages_resume_id_resumes"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_outreach_messages")),
    )
    op.create_index(
        "ix_outreach_messages_company_contact_type",
        "outreach_messages",
        ["company_id", "contact_id", "type"],
    )
    op.create_index(
        "uq_outreach_active_per_target_type",
        "outreach_messages",
        ["company_id", "contact_id", "type"],
        unique=True,
        postgresql_where=sa.text("status IN ('draft', 'approved')"),
    )
    op.create_index("ix_outreach_messages_status", "outreach_messages", ["status"])
    op.create_index(
        "ix_outreach_messages_parent_message_id", "outreach_messages", ["parent_message_id"]
    )

    for table in ("resumes", "outreach_messages"):
        op.execute(
            f"CREATE TRIGGER trg_{table}_updated_at BEFORE UPDATE ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
        )

    bind = op.get_bind()
    insert = sa.text(
        "INSERT INTO settings (key, value, updated_by) "
        "VALUES (:key, CAST(:value AS jsonb), 'system') ON CONFLICT (key) DO NOTHING"
    )
    for key, value in _NEW_SETTINGS.items():
        bind.execute(insert, {"key": key, "value": json.dumps(value)})
    _merge_routing_key("ai.model_routing", _ROUTING_ADDITIONS)
    _merge_routing_key("ai.model_fallback", _FALLBACK_ADDITIONS)


def downgrade() -> None:
    bind = op.get_bind()
    _unmerge_routing_key("ai.model_routing", _ROUTING_ADDITIONS)
    _unmerge_routing_key("ai.model_fallback", _FALLBACK_ADDITIONS)
    bind.execute(
        sa.text("DELETE FROM settings WHERE key IN :keys").bindparams(
            sa.bindparam("keys", value=tuple(_NEW_SETTINGS), expanding=True)
        )
    )
    for table in ("outreach_messages", "resumes"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_updated_at ON {table}")
    op.drop_table("outreach_messages")
    op.drop_index("uq_resumes_default", table_name="resumes")
    op.drop_table("resumes")
