# Changelog

All notable changes to **AI Internship Hunter**. Milestone-based (see
[`docs/ROADMAP.md`](docs/ROADMAP.md)). Newest first.

The format loosely follows [Keep a Changelog](https://keepachangelog.com/). This project has
no public release cadence yet; each milestone lands on `main` behind a PR.

## [Unreleased]

### M2 — Discovery framework + providers

**Added**
- **`core/http.PoliteClient`** — async HTTP client with per-host rate limiting, retry/backoff
  (honouring `Retry-After`), `robots.txt` checks for HTML fetches, and in-run ETag conditional
  GETs.
- **Provider plugin framework** (`integrations/sources/`): `SourceProvider` protocol,
  `RawCompany`/`RawJob` DTOs, `DiscoveryContext`, and a `settings`-driven registry
  (`providers.enabled` / `providers.config`, both UI-editable).
- **7 providers**: `greenhouse`, `lever`, `ashby` (ATS JSON APIs), `yc` (yc-oss dataset),
  `rss` (feedparser), `careers_page` (heuristic + per-domain CSS override), `vc_portfolio`
  (config-driven CSS/JSON extractors). Each contract-tested against a recorded fixture.
- **`domains/companies/scoring.py`** — deterministic weighted scorer
  (`ai_domain_match`, `has_internship_role`, `hiring_recency`, `small_team`, `stack_match`,
  `location_fit`) → `discovery_score` (0–100) + `priority` bucket. Weights from
  `settings["scoring.weights"]`.
- **Discovery pipeline** (`pipelines/discovery.py`): async fan-out (`asyncio.gather`) → normalize
  → dedup (`core/dedup`) → score → upsert `companies` / `jobs` / `company_sources`. Emits
  per-provider `stage_runs`, tolerates partial failure, supports cooperative cancellation.
- Migration `0004_pipeline_runs`: `pipeline_runs` + `stage_runs` execution-tracking tables.
- `CompanyService.ingest` / `JobService.ingest` — upsert semantics for the pipeline (fill blanks,
  preserve operator edits) distinct from `create()`.
- API: `POST /pipeline/stages/discovery:run` (owner or n8n service token → `202` + `run_id`),
  `GET /pipeline/runs`, `GET /pipeline/runs/{id}` (n8n poll target, includes `stage_runs` +
  `next`), `POST /pipeline/runs/{id}/cancel`, `GET /pipeline/providers`,
  `PATCH /pipeline/providers/{key}`.
- Celery `workers.run_discovery_task`; `app.cli pipeline run discovery [--providers a,b]`.
- n8n `infra/n8n/10-daily-discovery.json` — 09:00 cron → trigger → poll loop → branch on
  status / `companies_new`, with HTTP retry + failure alert.
- Frontend: **Providers** admin page (toggle + JSON config editor + last-run status),
  **Discovery** runs page (list + per-run stage drill-down + auto-refresh + "Run now"), and
  `source` / `discovery_score` columns on the company list.
- Deps: `feedparser`, `beautifulsoup4`, `lxml`, `pytest-asyncio`.

**Decisions**
- ADR-023: discovery fetches async, persists synchronously (keeps ADR-020's sync DB layer).
- ADR-024: ATS/aggregator providers skip `robots.txt` (documented public APIs); HTML providers
  honour it.

**Not in scope**: contact discovery (M4), AI research (M3), outreach.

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
