"""m7/m8: threads + inbound_messages; bulk + reply settings

Revision ID: 0009_m7_m8_threads
Revises: 0008_m6_email_queue
Create Date: 2026-09-10

M7 adds only settings (bulk mode overrides, bounce-rate guard). M8 adds the
``threads`` + ``inbound_messages`` tables (DATABASE.md section 5) and the reply
settings. All seeds are idempotent (mirror ``app.domains.settings.defaults``).
"""

from __future__ import annotations

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009_m7_m8_threads"
down_revision: str | None = "0008_m6_email_queue"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUS = "'active', 'awaiting_reply', 'replied', 'closed'"
_SENTIMENT = (
    "'positive', 'interested', 'neutral', 'not_now', 'rejection', 'auto_reply', 'unknown'"
)
_CLOSED = "'replied', 'max_followups', 'manual', 'bounced'"

_NEW_SETTINGS: dict[str, object] = {
    "sending.mode_overrides": {},
    "sending.bounce_rate_window_hours": 24,
    "sending.bounce_rate_min_sample": 10,
    "followups.close_grace_days": 2,
    "replies.poll_query": "in:inbox newer_than:2d",
    "replies.classifier_llm_enabled": False,
}


def upgrade() -> None:
    op.create_table(
        "threads",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("company_id", sa.UUID(), nullable=False),
        sa.Column("contact_id", sa.UUID(), nullable=True),
        sa.Column("gmail_thread_id", sa.Text(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=True),
        sa.Column(
            "status", sa.Text(), server_default=sa.text("'awaiting_reply'"), nullable=False
        ),
        sa.Column("sentiment", sa.Text(), server_default=sa.text("'unknown'"), nullable=False),
        sa.Column("followups_sent", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("max_followups", sa.Integer(), server_default=sa.text("2"), nullable=False),
        sa.Column("next_followup_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_inbound_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_outbound_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(f"status IN ({_STATUS})", name=op.f("ck_threads_status")),
        sa.CheckConstraint(f"sentiment IN ({_SENTIMENT})", name=op.f("ck_threads_sentiment")),
        sa.CheckConstraint(
            f"closed_reason IS NULL OR closed_reason IN ({_CLOSED})",
            name=op.f("ck_threads_closed_reason"),
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
            name=op.f("fk_threads_company_id_companies"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["contact_id"],
            ["contacts.id"],
            name=op.f("fk_threads_contact_id_contacts"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_threads")),
    )
    op.create_index("uq_threads_gmail_thread_id", "threads", ["gmail_thread_id"], unique=True)
    op.create_index(
        "ix_threads_status_next_followup_at", "threads", ["status", "next_followup_at"]
    )
    op.create_index("ix_threads_company_id", "threads", ["company_id"])

    op.create_table(
        "inbound_messages",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("thread_id", sa.UUID(), nullable=False),
        sa.Column("gmail_message_id", sa.Text(), nullable=False),
        sa.Column("from_email", postgresql.CITEXT(), nullable=True),
        sa.Column("subject", sa.Text(), nullable=True),
        sa.Column("snippet", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "is_auto_reply", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("intent", sa.Text(), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["thread_id"],
            ["threads.id"],
            name=op.f("fk_inbound_messages_thread_id_threads"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inbound_messages")),
    )
    op.create_index(
        "uq_inbound_messages_gmail_message_id",
        "inbound_messages",
        ["gmail_message_id"],
        unique=True,
    )
    op.create_index(
        "ix_inbound_messages_thread_id_received_at",
        "inbound_messages",
        ["thread_id", "received_at"],
    )
    op.create_index(
        "ix_inbound_messages_unprocessed",
        "inbound_messages",
        ["processed_at"],
        postgresql_where=sa.text("processed_at IS NULL"),
    )

    op.execute(
        "CREATE TRIGGER trg_threads_updated_at BEFORE UPDATE ON threads "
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
    op.execute("DROP TRIGGER IF EXISTS trg_threads_updated_at ON threads")
    op.drop_table("inbound_messages")
    op.drop_table("threads")
