"""m1: companies, company_sources, contacts, jobs, suppression_list

Revision ID: 0003_m1_core_entities
Revises: 0002_seed_defaults
Create Date: 2026-09-06

See DATABASE.md section 2. Enums are native PostgreSQL types; churn-prone sets use
text + CHECK. `updated_at` triggers reuse `set_updated_at()` from 0001.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_m1_core_entities"
down_revision: str | None = "0002_seed_defaults"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ENUM_TYPES = ("company_priority", "company_status", "role_category", "email_status")
_UPDATED_AT_TABLES = ("companies", "contacts", "jobs")

company_priority = postgresql.ENUM(
    "dream", "high", "normal", "low", name="company_priority", create_type=False
)
company_status = postgresql.ENUM(
    "discovered",
    "researching",
    "researched",
    "contact_pending",
    "ready",
    "in_outreach",
    "engaged",
    "paused",
    "closed",
    name="company_status",
    create_type=False,
)
role_category = postgresql.ENUM(
    "founder",
    "co_founder",
    "cto",
    "vp_engineering",
    "head_engineering",
    "engineering_manager",
    "ai_lead",
    "ml_lead",
    "hiring_manager",
    "recruiter",
    "other",
    name="role_category",
    create_type=False,
)
email_status = postgresql.ENUM(
    "unknown", "guessed", "verified", "risky", "bounced", name="email_status", create_type=False
)


def upgrade() -> None:
    bind = op.get_bind()
    for enum in (company_priority, company_status, role_category, email_status):
        enum.create(bind, checkfirst=True)

    # `unaccent()` is not IMMUTABLE, so it cannot appear in an index expression directly.
    # This thin wrapper pins the dictionary and is safe to index on.
    op.execute(
        "CREATE FUNCTION immutable_unaccent(text) RETURNS text "
        "LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT "
        "AS $$ SELECT unaccent('unaccent', $1) $$"
    )

    op.create_table(
        "companies",
        sa.Column(
            "id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("slug", postgresql.CITEXT(), nullable=False),
        sa.Column("domain", postgresql.CITEXT(), nullable=True),
        sa.Column("website", sa.Text(), nullable=True),
        sa.Column("careers_url", sa.Text(), nullable=True),
        sa.Column("linkedin_url", sa.Text(), nullable=True),
        sa.Column("location", sa.Text(), nullable=True),
        sa.Column("hq_country", sa.String(length=2), nullable=True),
        sa.Column("size_bucket", sa.Text(), nullable=True),
        sa.Column(
            "funding_stage", sa.Text(), server_default=sa.text("'unknown'"), nullable=False
        ),
        sa.Column(
            "ai_domains",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column(
            "hiring_status", sa.Text(), server_default=sa.text("'unknown'"), nullable=False
        ),
        sa.Column("has_internships", sa.Boolean(), nullable=True),
        sa.Column("discovery_score", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column(
            "priority", company_priority, server_default=sa.text("'normal'"), nullable=False
        ),
        sa.Column(
            "status", company_status, server_default=sa.text("'discovered'"), nullable=False
        ),
        sa.Column("cooldown_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "queue_paused", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("first_source_key", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "funding_stage IN ('pre-seed', 'seed', 'series-a', 'series-b', 'series-c+', "
            "'public', 'bootstrapped', 'unknown')",
            name=op.f("ck_companies_funding_stage"),
        ),
        sa.CheckConstraint(
            "hiring_status IN ('actively-hiring', 'some-roles', 'no-roles', 'unknown')",
            name=op.f("ck_companies_hiring_status"),
        ),
        sa.CheckConstraint(
            "size_bucket IS NULL OR size_bucket IN ('1-10', '11-50', '51-200', '201-500', "
            "'501-1000', '1000+')",
            name=op.f("ck_companies_size_bucket"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_companies")),
        sa.UniqueConstraint("slug", name=op.f("uq_companies_slug")),
    )
    op.create_index(
        "ix_companies_ai_domains", "companies", ["ai_domains"], postgresql_using="gin"
    )
    op.create_index(
        "ix_companies_cooldown_until",
        "companies",
        ["cooldown_until"],
        postgresql_where=sa.text("cooldown_until IS NOT NULL"),
    )
    op.create_index("ix_companies_deleted_at", "companies", ["deleted_at"])
    op.create_index(
        "ix_companies_name_trgm",
        "companies",
        ["name"],
        postgresql_using="gin",
        postgresql_ops={"name": "gin_trgm_ops"},
    )
    op.create_index(
        "ix_companies_status_priority", "companies", ["status", "priority"]
    )
    op.create_index(
        "uq_companies_domain",
        "companies",
        ["domain"],
        unique=True,
        postgresql_where=sa.text("domain IS NOT NULL AND deleted_at IS NULL"),
    )

    op.create_table(
        "suppression_list",
        sa.Column(
            "id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("value", postgresql.CITEXT(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('email', 'domain')", name=op.f("ck_suppression_list_kind")
        ),
        sa.CheckConstraint(
            "reason IN ('bounce', 'complaint', 'opt_out', 'manual', 'gdpr')",
            name=op.f("ck_suppression_list_reason"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_suppression_list")),
        sa.UniqueConstraint("value", name=op.f("uq_suppression_list_value")),
    )

    op.create_table(
        "company_sources",
        sa.Column(
            "id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("company_id", sa.UUID(), nullable=False),
        sa.Column("source_key", sa.Text(), nullable=False),
        sa.Column("external_id", sa.Text(), nullable=True),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("raw_payload", postgresql.JSONB(), nullable=True),
        sa.Column(
            "first_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
            name=op.f("fk_company_sources_company_id_companies"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_company_sources")),
    )
    op.create_index("ix_company_sources_company_id", "company_sources", ["company_id"])
    op.create_index("ix_company_sources_last_seen_at", "company_sources", ["last_seen_at"])
    op.create_index(
        "uq_company_sources_source_key_external_id",
        "company_sources",
        ["source_key", "external_id"],
        unique=True,
        postgresql_where=sa.text("external_id IS NOT NULL"),
    )

    op.create_table(
        "contacts",
        sa.Column(
            "id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("company_id", sa.UUID(), nullable=False),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("first_name", sa.Text(), nullable=True),
        sa.Column("last_name", sa.Text(), nullable=True),
        sa.Column("role_title", sa.Text(), nullable=True),
        sa.Column(
            "role_category", role_category, server_default=sa.text("'other'"), nullable=False
        ),
        sa.Column(
            "seniority", sa.Text(), server_default=sa.text("'unknown'"), nullable=False
        ),
        sa.Column(
            "is_decision_maker",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("linkedin_url", sa.Text(), nullable=True),
        sa.Column("github_url", sa.Text(), nullable=True),
        sa.Column("email", postgresql.CITEXT(), nullable=True),
        sa.Column("email_source", sa.Text(), nullable=True),
        sa.Column(
            "email_status", email_status, server_default=sa.text("'unknown'"), nullable=False
        ),
        sa.Column("email_confidence", sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column("discovery_score", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "seniority IN ('c_level', 'vp', 'director', 'lead', 'manager', 'senior', "
            "'mid', 'unknown')",
            name=op.f("ck_contacts_seniority"),
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
            name=op.f("fk_contacts_company_id_companies"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contacts")),
    )
    op.create_index(
        "ix_contacts_company_id_role_category", "contacts", ["company_id", "role_category"]
    )
    op.create_index("ix_contacts_deleted_at", "contacts", ["deleted_at"])
    op.create_index("ix_contacts_email_status", "contacts", ["email_status"])
    op.create_index(
        "uq_contacts_company_id_name",
        "contacts",
        ["company_id", sa.literal_column("lower(immutable_unaccent(full_name))")],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "uq_contacts_email",
        "contacts",
        ["email"],
        unique=True,
        postgresql_where=sa.text("email IS NOT NULL AND deleted_at IS NULL"),
    )
    op.create_index(
        "uq_contacts_linkedin_url",
        "contacts",
        ["linkedin_url"],
        unique=True,
        postgresql_where=sa.text("linkedin_url IS NOT NULL AND deleted_at IS NULL"),
    )

    op.create_table(
        "jobs",
        sa.Column(
            "id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("company_id", sa.UUID(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("ats_provider", sa.Text(), nullable=True),
        sa.Column("ats_job_id", sa.Text(), nullable=True),
        sa.Column("location", sa.Text(), nullable=True),
        sa.Column("is_remote", sa.Boolean(), nullable=True),
        sa.Column("employment_type", sa.Text(), nullable=True),
        sa.Column(
            "is_internship", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "is_early_career", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("description_hash", sa.Text(), nullable=True),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "discovered_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("status", sa.Text(), server_default=sa.text("'open'"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "employment_type IS NULL OR employment_type IN ('full-time', 'part-time', "
            "'internship', 'contract', 'temporary', 'other')",
            name=op.f("ck_jobs_employment_type"),
        ),
        sa.CheckConstraint(
            "status IN ('open', 'closed', 'unknown')", name=op.f("ck_jobs_status")
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
            name=op.f("fk_jobs_company_id_companies"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jobs")),
        sa.UniqueConstraint("url", name=op.f("uq_jobs_url")),
    )
    op.create_index(
        "ix_jobs_company_id_is_internship_status",
        "jobs",
        ["company_id", "is_internship", "status"],
    )
    op.create_index(
        "ix_jobs_status_posted_at",
        "jobs",
        ["status", sa.literal_column("posted_at DESC")],
    )
    op.create_index(
        "uq_jobs_ats_provider_ats_job_id",
        "jobs",
        ["ats_provider", "ats_job_id"],
        unique=True,
        postgresql_where=sa.text("ats_job_id IS NOT NULL"),
    )

    for table in _UPDATED_AT_TABLES:
        op.execute(
            f"CREATE TRIGGER trg_{table}_updated_at BEFORE UPDATE ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
        )


def downgrade() -> None:
    for table in _UPDATED_AT_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_updated_at ON {table}")

    op.drop_table("jobs")
    op.drop_table("contacts")
    op.drop_table("company_sources")
    op.drop_table("suppression_list")
    op.drop_table("companies")

    op.execute("DROP FUNCTION IF EXISTS immutable_unaccent(text)")

    bind = op.get_bind()
    for name in _ENUM_TYPES:
        postgresql.ENUM(name=name).drop(bind, checkfirst=True)
