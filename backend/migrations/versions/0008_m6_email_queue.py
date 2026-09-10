"""m6: email_queue + email_events + oauth_tokens.email_address

Revision ID: 0008_m6_email_queue
Revises: 0007_m5_outreach
Create Date: 2026-09-10

See DATABASE.md section 4. The queue ``status`` / event ``type`` are text + CHECK
(the vocab still gains reply/follow-up states in M7/M8). Idempotently seeds the new
``sending.*`` retry settings (mirrors ``app.domains.settings.defaults``).
"""

from __future__ import annotations

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008_m6_email_queue"
down_revision: str | None = "0007_m5_outreach"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_QUEUE_STATUS = (
    "'waiting_approval', 'waiting_cooldown', 'scheduled', 'sending', 'sent', "
    "'failed', 'cancelled', 'replied', 'followup_due', 'closed'"
)

_NEW_SETTINGS: dict[str, object] = {
    "sending.max_attempts": 5,
    "sending.retry_base_seconds": 300,
}


def upgrade() -> None:
    op.add_column("oauth_tokens", sa.Column("email_address", sa.Text(), nullable=True))

    op.create_table(
        "email_queue",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("outreach_message_id", sa.UUID(), nullable=False),
        sa.Column("company_id", sa.UUID(), nullable=False),
        sa.Column("contact_id", sa.UUID(), nullable=True),
        sa.Column("to_email", postgresql.CITEXT(), nullable=False),
        sa.Column("mode", sa.Text(), server_default=sa.text("'manual'"), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'scheduled'"), nullable=False),
        sa.Column("priority", sa.Integer(), server_default=sa.text("100"), nullable=False),
        sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cooldown_reason", sa.Text(), nullable=True),
        sa.Column("force_send", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default=sa.text("5"), nullable=False),
        sa.Column("gmail_thread_id", sa.Text(), nullable=True),
        sa.Column("gmail_message_id", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(f"status IN ({_QUEUE_STATUS})", name=op.f("ck_email_queue_status")),
        sa.CheckConstraint("mode IN ('manual', 'bulk')", name=op.f("ck_email_queue_mode")),
        sa.ForeignKeyConstraint(
            ["outreach_message_id"],
            ["outreach_messages.id"],
            name=op.f("fk_email_queue_outreach_message_id_outreach_messages"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
            name=op.f("fk_email_queue_company_id_companies"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["contact_id"],
            ["contacts.id"],
            name=op.f("fk_email_queue_contact_id_contacts"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_queue")),
    )
    op.create_index(
        "uq_email_queue_outreach_message_id", "email_queue", ["outreach_message_id"], unique=True
    )
    op.create_index(
        "ix_email_queue_status_scheduled_for", "email_queue", ["status", "scheduled_for"]
    )
    op.create_index("ix_email_queue_company_id_status", "email_queue", ["company_id", "status"])
    op.create_index("ix_email_queue_mode_status", "email_queue", ["mode", "status"])

    op.create_table(
        "email_events",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("email_queue_id", sa.UUID(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column(
            "payload", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["email_queue_id"],
            ["email_queue.id"],
            name=op.f("fk_email_events_email_queue_id_email_queue"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_events")),
    )
    op.create_index(
        "ix_email_events_email_queue_id_occurred_at",
        "email_events",
        ["email_queue_id", "occurred_at"],
    )

    op.execute(
        "CREATE TRIGGER trg_email_queue_updated_at BEFORE UPDATE ON email_queue "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )

    bind = op.get_bind()
    insert = sa.text(
        "INSERT INTO settings (key, value, updated_by) "
        "VALUES (:key, CAST(:value AS jsonb), 'system') ON CONFLICT (key) DO NOTHING"
    )
    for key, value in _NEW_SETTINGS.items():
        bind.execute(insert, {"key": key, "value": json.dumps(value)})


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("DELETE FROM settings WHERE key IN :keys").bindparams(
            sa.bindparam("keys", value=tuple(_NEW_SETTINGS), expanding=True)
        )
    )
    op.execute("DROP TRIGGER IF EXISTS trg_email_queue_updated_at ON email_queue")
    op.drop_table("email_events")
    op.drop_table("email_queue")
    op.drop_column("oauth_tokens", "email_address")
