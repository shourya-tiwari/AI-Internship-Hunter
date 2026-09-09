"""m4: contact-discovery provenance + email candidates + EU/UK review gate

Revision ID: 0006_m4_contacts_enrichment
Revises: 0005_m3_research
Create Date: 2026-09-09

Adds provenance / email-candidate / verification columns to ``contacts`` (jsonb,
ADR-014 - the enrichment payload evolves; hot fields are promoted onto the row),
a ``review_status`` column for the EU/UK gate (compliance.md / ADR-012), and
idempotently seeds the new ``contacts.*`` settings (mirrors
``app.domains.settings.defaults``).
"""

from __future__ import annotations

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_m4_contacts_enrichment"
down_revision: str | None = "0005_m3_research"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NEW_CONTACT_SETTINGS: dict[str, object] = {
    "contacts.people_providers": ["site_pages", "job_postings"],
    "contacts.enrichment_providers": ["pattern"],
    "contacts.email_verification_mode": "mx",
    "contacts.smtp_probe_from": "",
    "contacts.discovery_batch_limit": 20,
    "contacts.min_email_confidence": 0.5,
    "contacts.eu_review_required": True,
}

_REVIEW_STATUSES = ("ok", "review_required", "cleared")


def upgrade() -> None:
    op.add_column(
        "contacts",
        sa.Column(
            "provenance",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "contacts",
        sa.Column(
            "email_candidates",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column("contacts", sa.Column("email_verified_at", sa.DateTime(timezone=True)))
    op.add_column("contacts", sa.Column("email_verification_method", sa.Text()))
    op.add_column("contacts", sa.Column("discovery_source", sa.Text()))
    op.add_column(
        "contacts",
        sa.Column(
            "review_status",
            sa.Text(),
            server_default=sa.text("'ok'"),
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "ck_contacts_review_status",
        "contacts",
        "review_status IN ('ok', 'review_required', 'cleared')",
    )
    op.create_index("ix_contacts_review_status", "contacts", ["review_status"])

    bind = op.get_bind()
    insert = sa.text(
        "INSERT INTO settings (key, value, updated_by) "
        "VALUES (:key, CAST(:value AS jsonb), 'system') "
        "ON CONFLICT (key) DO NOTHING"
    )
    for key, value in _NEW_CONTACT_SETTINGS.items():
        bind.execute(insert, {"key": key, "value": json.dumps(value)})


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("DELETE FROM settings WHERE key IN :keys").bindparams(
            sa.bindparam("keys", value=tuple(_NEW_CONTACT_SETTINGS), expanding=True)
        )
    )
    op.drop_index("ix_contacts_review_status", table_name="contacts")
    op.drop_constraint("ck_contacts_review_status", "contacts", type_="check")
    op.drop_column("contacts", "review_status")
    op.drop_column("contacts", "discovery_source")
    op.drop_column("contacts", "email_verification_method")
    op.drop_column("contacts", "email_verified_at")
    op.drop_column("contacts", "email_candidates")
    op.drop_column("contacts", "provenance")
