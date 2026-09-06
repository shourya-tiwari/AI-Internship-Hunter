# Changelog

All notable changes to **AI Internship Hunter**. Milestone-based (see
[`docs/ROADMAP.md`](docs/ROADMAP.md)). Newest first.

The format loosely follows [Keep a Changelog](https://keepachangelog.com/). This project has
no public release cadence yet; each milestone lands on `main` behind a PR.

## [Unreleased]

### M1 — Manual data foundation

**Added**
- **Companies, Contacts, Jobs** domains with full manual CRUD, server-side search (`q`),
  filtering, allow-listed sorting, and pagination (`{data, meta}` envelope).
- Migration `0003_m1_core_entities`: `companies`, `company_sources`, `contacts`, `jobs`,
  `suppression_list`; native PG enums (`company_priority`, `company_status`, `role_category`,
  `email_status`); partial-unique and `pg_trgm` / GIN indexes; `immutable_unaccent()` helper.
- **`core/dedup`** — reusable normalizers (`normalize_domain` via offline `tldextract`,
  `normalize_linkedin_url`, `slugify`, `normalize_name_key`) and a model-agnostic
  `DuplicateMatcher` (exact + `pg_trgm` fuzzy). Company/contact/job creation de-dupes and
  returns `409` with `existing_id` on a match.
- Deterministic role classification for contacts and internship / early-career classification
  for jobs (rules only, no AI). Explicit field values override the classifier.
- Suppression list: contact hard-delete (GDPR) and company soft-delete can optionally record
  an email / domain block. Enforcement lands with the email subsystem (M6).
- Endpoints: `GET/POST /companies`, `GET/PATCH/DELETE /companies/{id}`,
  `GET /companies/{id}/jobs`, `GET /companies/{id}/contacts`; `GET/POST /contacts`,
  `GET/PATCH/DELETE /contacts/{id}`; `GET/POST /jobs`, `GET/PATCH/DELETE /jobs/{id}`.
- `core/pagination.apply_sort` (sortable-column allow-list) and `list_envelope` helper.
- `AppError` gained an `extra` field for structured problem+json details (e.g. `existing_id`).
- **Frontend**: Companies / Contacts / Jobs management pages (list, filters, search, sort,
  pagination, create / edit / delete dialogs), a company detail page with Overview / Jobs /
  Contacts tabs, and live counts on the dashboard. Reusable `FormDialog` maps server `422`
  field errors back onto inputs.

**Changed**
- Tests reorganised into `tests/unit/` and `tests/integration/`.
- `import-linter` contracts simplified: `profile`/`settings` independence kept; the
  "no cross-domain repository/router" rule is now a review guideline (a domain may reuse
  another's models / service).
- mypy relaxes its strictest rules for `tests/*` only.
- Frontend linting switched from the deprecated `next lint` / `eslint-config-next` to
  `prettier --check` + `tsc --noEmit`. `eslint-config-next` transitively pulled a broken
  optional wasm dependency chain (`@unrs/resolver-binding-wasm32-wasi` → `@emnapi/*`) that
  made `npm ci` fail; a proper flat-config ESLint setup can be added back in hardening.

**Deferred out of M1** (see ADR-022)
- `applications` lifecycle table + pipeline board — no data until outreach exists (M5+).
- Company scoring rubric — meaningful once discovery ingests at volume (M2).
- In-process event bus — added with its first consumer.

### M0 — Walking skeleton

**Added**
- Monorepo: FastAPI backend (+ Celery worker/beat), Next.js frontend, Docker Compose, CI.
- `core/`: config, structured logging + correlation id, RFC 9457 problem+json errors,
  sync SQLAlchemy 2.0, pluggable auth (dev token / Supabase JWT; owner + service scopes).
- Domains `settings` (runtime knobs) and `profile` (singleton); endpoints `/health`,
  `/health/ready`, `/me`, `/profile`, `/settings`.
- Migrations `0001_baseline` + `0002_seed_defaults`; Celery Beat heartbeat; `app.cli`.
- n8n `00-ping-backend` workflow; `.github/workflows/ci.yml`.
- ADR-020 (sync SQLAlchemy), ADR-021 (bundled Postgres in Compose).
