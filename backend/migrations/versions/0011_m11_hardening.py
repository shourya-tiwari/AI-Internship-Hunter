"""m11: dead_letter_tasks + idempotency_keys; retention settings; suppression reason

Revision ID: 0011_m11_hardening
Revises: 0010_m9_m10_notifications
Create Date: 2026-09-10

M11 adds two ops tables (``dead_letter_tasks`` for exhausted Celery tasks,
``idempotency_keys`` for the ``:run`` replay cache), widens the
``suppression_list`` reason CHECK to allow ``'retention'`` (the 12-month
unengaged-contact purge), and seeds the ``retention.*`` settings. All seeds are
idempotent and mirror ``app.domains.settings.defaults``.
"""

from __future__ import annotations

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011_m11_hardening"
down_revision: str | None = "0010_m9_m10_notifications"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_DLQ_STATUS = "'pending', 'requeued', 'discarded'"

_OLD_REASON = "reason IN ('bounce', 'complaint', 'opt_out', 'manual', 'gdpr')"
_NEW_REASON = "reason IN ('bounce', 'complaint', 'opt_out', 'manual', 'gdpr', 'retention')"

_NEW_SETTINGS: dict[str, object] = {
    "retention.activity_log_days": 180,
    "retention.llm_calls_days": 120,
    "retention.raw_payload_days": 90,
    "retention.pipeline_run_days": 90,
    "retention.notification_days": 90,
    "retention.idempotency_key_hours": 48,
    "retention.unengaged_contact_days": 365,
}


def upgrade() -> None:
    op.create_table(
        "dead_letter_tasks",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("task_name", sa.Text(), nullable=False),
        sa.Column("task_id", sa.Text(), nullable=True),
        sa.Column(
            "args", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False
        ),
        sa.Column(
            "kwargs", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.Column("error", sa.Text(), nullable=False),
        sa.Column("traceback", sa.Text(), nullable=True),
        sa.Column("retries", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("correlation_id", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("handled_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(f"status IN ({_DLQ_STATUS})", name=op.f("ck_dead_letter_tasks_status")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dead_letter_tasks")),
    )
    op.create_index(
        "ix_dead_letter_tasks_status_created_at",
        "dead_letter_tasks",
        ["status", "created_at"],
    )

    op.create_table(
        "idempotency_keys",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("request_key", sa.Text(), nullable=False),
        sa.Column("method", sa.Text(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column(
            "response_body", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_idempotency_keys")),
    )
    op.create_index("ix_idempotency_keys_created_at", "idempotency_keys", ["created_at"])

    # widen the suppression reason CHECK
    op.execute(
        "ALTER TABLE suppression_list DROP CONSTRAINT ck_suppression_list_reason"
    )
    op.execute(
        f"ALTER TABLE suppression_list ADD CONSTRAINT ck_suppression_list_reason CHECK ({_NEW_REASON})"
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
    bind.execute(sa.text("DELETE FROM suppression_list WHERE reason = 'retention'"))
    op.execute("ALTER TABLE suppression_list DROP CONSTRAINT ck_suppression_list_reason")
    op.execute(
        f"ALTER TABLE suppression_list ADD CONSTRAINT ck_suppression_list_reason CHECK ({_OLD_REASON})"
    )
    op.drop_table("idempotency_keys")
    op.drop_table("dead_letter_tasks")
