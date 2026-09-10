"""m9/m10: notifications + activity_log + reports; notification settings

Revision ID: 0010_m9_m10_notifications
Revises: 0009_m7_m8_threads
Create Date: 2026-09-10

M9 adds ``notifications`` (one row per event x routed channel, delivered by a Beat
loop) and the ``notifications.*`` routing settings. M10 adds ``activity_log`` (the
searchable operator timeline, pg_trgm GIN index) and ``reports`` (daily/weekly/
monthly summaries, idempotent on ``(kind, period_key)``). All seeds are idempotent
and mirror ``app.domains.settings.defaults``.
"""

from __future__ import annotations

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010_m9_m10_notifications"
down_revision: str | None = "0009_m7_m8_threads"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NOTIF_STATUS = "'pending', 'sent', 'retrying', 'failed', 'skipped'"
_NOTIF_CHANNEL = "'telegram', 'discord', 'email'"

_NEW_SETTINGS: dict[str, object] = {
    "notifications.enabled": True,
    "notifications.default_channels": ["telegram"],
    "notifications.max_attempts": 5,
    "notifications.retry_base_seconds": 60,
}


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    # -- notifications (M9) ------------------------------------------------
    op.create_table(
        "notifications",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column(
            "payload", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default=sa.text("5"), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(f"status IN ({_NOTIF_STATUS})", name=op.f("ck_notifications_status")),
        sa.CheckConstraint(
            f"channel IN ({_NOTIF_CHANNEL})", name=op.f("ck_notifications_channel")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notifications")),
    )
    op.create_index(
        "ix_notifications_status_next_attempt_at",
        "notifications",
        ["status", "next_attempt_at"],
    )
    op.create_index(
        "ix_notifications_event_type_created_at",
        "notifications",
        ["event_type", "created_at"],
    )
    op.execute(
        "CREATE TRIGGER trg_notifications_updated_at BEFORE UPDATE ON notifications "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )

    # -- activity_log (M10) ---------------------------------------------------
    op.create_table(
        "activity_log",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("search", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("entity_type", sa.Text(), nullable=True),
        sa.Column("entity_id", sa.Text(), nullable=True),
        sa.Column(
            "payload", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "occurred_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_activity_log")),
    )
    op.execute("CREATE INDEX ix_activity_log_occurred_at ON activity_log (occurred_at DESC)")
    op.execute(
        "CREATE INDEX ix_activity_log_type_occurred_at ON activity_log (type, occurred_at DESC)"
    )
    op.execute(
        "CREATE INDEX ix_activity_log_search ON activity_log "
        "USING gin (search gin_trgm_ops)"
    )

    # -- reports (M10) ------------------------------------------------------
    op.create_table(
        "reports",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("period_key", sa.Text(), nullable=False),
        sa.Column(
            "stats", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("rendered_md", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('daily', 'weekly', 'monthly')", name=op.f("ck_reports_kind")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reports")),
    )
    op.create_index(
        "uq_reports_kind_period_key", "reports", ["kind", "period_key"], unique=True
    )
    op.execute(
        "CREATE TRIGGER trg_reports_updated_at BEFORE UPDATE ON reports "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )

    # -- settings seed ---------------------------------------------------------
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
    op.execute("DROP TRIGGER IF EXISTS trg_reports_updated_at ON reports")
    op.execute("DROP TRIGGER IF EXISTS trg_notifications_updated_at ON notifications")
    op.drop_table("reports")
    op.drop_table("activity_log")
    op.drop_table("notifications")
