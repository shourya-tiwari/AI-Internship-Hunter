# TASKS.md

Task tracker for **AI Internship Hunter**. Organized by milestone (see [`ROADMAP.md`](./ROADMAP.md))
then by track: **Backend · Frontend · Automation (n8n) · AI · Data/DB · DevOps · Docs**.

Check a box only when it meets the milestone's completion criteria and has tests. Keep this file
updated in the same PR as the work.

`☐` todo `◐` in progress `☑` done `⊘` dropped/deferred

---

## M0 — Walking skeleton  ✅ complete (branch `feat/m0-walking-skeleton`)

### DevOps
- ☑ Create monorepo layout: `backend/`, `frontend/`, `infra/`, `docs/`, root `README.md`
- ☑ `backend/pyproject.toml` (FastAPI, SQLAlchemy 2.0, Alembic, pydantic-settings, structlog, celery, redis, httpx, tenacity, typer)
- ☑ Tooling config: ruff (lint+format), mypy (strict), pytest+coverage, import-linter (3 boundary contracts)
- ☑ `frontend/` Next.js (App Router) + TypeScript + Tailwind + hand-written shadcn-style primitives + TanStack Query + eslint/prettier
- ☑ `infra/docker-compose.yml`: db, redis, migrate, api, worker, beat, web, n8n *(db bundled for local; dropped in prod — see ADR-021)*
- ☑ Dockerfiles: `Dockerfile.api`, `Dockerfile.worker`, `Dockerfile.web`
- ☑ `.env.example` (root + `backend/` + `frontend/`); secrets from env only
- ☑ CI pipeline (`.github/workflows/ci.yml`): lint → typecheck → tests → migrations on throwaway Postgres → build images → export `docs/openapi.json` *(runs on first push/PR)*
- ☑ Pre-commit hooks (`.pre-commit-config.yaml`: ruff, ruff-format, mypy, import-linter, file hygiene)

### Backend
- ☑ App factory (`app/main.py`): correlation-id + CORS middleware, exception handlers, lifespan
- ☑ `core/config.py` — typed env settings (pydantic-settings), `NoDecode` list parsing
- ☑ `core/logging.py` — structlog JSON + correlation-id contextvar + pure-ASGI middleware
- ☑ `core/errors.py` — `AppError` hierarchy → RFC 9457 `problem+json`; validation + HTTP + catch-all handlers
- ☑ `core/db.py` — sync engine, `get_db` dependency, `session_scope`, `Base` w/ naming convention (ADR-020)
- ☑ `core/security.py` — `require_owner` (dev token / Supabase JWT), `require_service`, `require_owner_or_service`
- ☑ `core/pagination.py` + `core/responses.py` — list params + `{data,meta}` envelopes
- ☑ Routers: `GET /api/v1/health`, `GET /api/v1/health/ready` (DB check; redis/gmail reported), `GET /api/v1/me`
- ☑ `GET/PATCH /api/v1/settings`, `GET/PUT /api/v1/profile` (domains `settings`, `profile`)
- ☑ `app/cli.py` — Typer entrypoint: `version`, `db upgrade|current`, `pipeline list|run` (stub)

### Data/DB
- ☐ Supabase project provisioned; connection string in env *(deferred — dev/CI use local Postgres; Supabase wired when the operator creates the project, no code change)*
- ☑ Alembic init + `env.py` wired to app config + `app.models` metadata
- ☑ `0001_baseline`: extensions (`pgcrypto`, `pg_trgm`, `citext`, `unaccent`), `profile`, `settings`, `oauth_tokens`, `gmail_sync_state`, `set_updated_at()` + triggers — reversible
- ☑ `0002_seed_defaults`: empty `profile` singleton, `settings` defaults (mirrors `defaults.py`; a test asserts parity)

### Automation
- ☑ n8n container with persistent volume (`n8n-data`) for workflows + credentials
- ☑ Workflow `infra/n8n/00-ping-backend.json`: 5-min cron → `GET /api/v1/health` → IF status==ok → NoOp / StopAndError
- ☑ Document n8n ⇄ backend auth (service token env var, base URL) — README + ARCHITECTURE §12

### AI
- ☑ `integrations/llm/base.py` — `LLMProvider` protocol + `LLMResult`/`LLMUsage` DTOs (no impl)

### Frontend
- ☑ Login page (Supabase password *or* dev-token) + `AuthProvider` session context + auth guard in `AppShell`
- ☑ App shell: sidebar nav (Dashboard, Companies, Queue, Conversations, Pipeline, Settings), light/dark tokens
- ☑ Dashboard page calling `/api/v1/me` + placeholder metric cards (real aggregates in M10)
- ☑ API client (`lib/api.ts`) with bearer header + `problem+json` → `ApiError` parsing

### Docs
- ☑ Root `README.md`: what it is, quickstart, links to `docs/*`
- ☑ Update `CLAUDE.md` with real commands
- ☑ `DECISIONS.md` ADRs 001–019 recorded; **added ADR-020 (sync SQLAlchemy), ADR-021 (bundled Postgres in compose)**

---

## M1 — Companies, contacts, jobs (manual)  ✅ complete (branch `feat/m1-manual-data-foundation`)

Scope trimmed per **ADR-022**: `applications` + pipeline board, the company scoring rubric,
and the event bus are deferred (no data / no consumer yet).

### Data/DB
- ☑ Migration `0003_m1_core_entities`: `companies`, `company_sources`, `jobs`, `contacts`, `suppression_list`
- ☑ Enums: `company_priority`, `company_status`, `role_category`, `email_status` (native PG)
- ☑ Indexes per `DATABASE.md` (partial uniques, `pg_trgm` + array GIN); `immutable_unaccent()` wrapper
- ☑ Migration reversible; verified up/down; `alembic check` reports no drift
- ⊘ `applications`, `application_stage_history` → deferred (ADR-022)

### Backend
- ☑ `domains/companies`: model, schema, repository, service, router (list/filter/sort/paginate, get, create, patch, soft-delete, + optional domain suppression)
- ☑ `domains/jobs`: model, schema, repository, service, router (full CRUD, dedup on URL / ATS id)
- ☑ `domains/contacts`: model, schema, repository, service, router (CRUD, GDPR hard-delete + optional email suppress)
- ☑ `domains/suppression`: shared model + service (record-only in M1)
- ☑ **`core/dedup.py`**: `normalize_domain` (tldextract, offline), `normalize_linkedin_url`, `slugify`, `normalize_name_key`, model-agnostic `DuplicateMatcher`; per-domain `find_duplicate()`
- ☑ Role classifier: title → `role_category` + `seniority` + `is_decision_maker` (rules)
- ☑ Job classifier: title/description → `is_internship` + `is_early_career` (rules)
- ☑ `core/pagination.apply_sort` (sortable allow-list) + `list_envelope`
- ⊘ `domains/companies/scoring.py` → deferred to M2 (ADR-022)
- ⊘ `core/events.py` → deferred until first consumer (ADR-022)
- ⊘ merge() for duplicates → deferred (no UI need yet; 409 + `existing_id` is enough)

### Frontend
- ☑ Companies list: table, filters (status/priority/ai_domain), search, sort, pagination, create/edit/delete
- ☑ Company detail: header + tabs (Overview, Jobs, Contacts) with inline add
- ☑ Contacts + Jobs list pages: table, filters, search, pagination, create/edit/delete
- ☑ Create/edit dialog maps server `422` field errors back to inputs; `409` shows the conflict message
- ☑ Dashboard shows live Companies / Contacts / Jobs / Internships counts
- ⊘ Pipeline board → deferred with `applications` (ADR-022)

### AI
- ⊘ LLM assist for classification — dropped for M1 (rules are sufficient)

### Docs
- ☑ `TASKS.md`, `ROADMAP.md`, `API_SPEC.md`, `DATABASE.md`, `DECISIONS.md` (ADR-022), `CHANGELOG.md` updated
- ☑ `docs/openapi.json` regenerated (13 paths)

---

## M2 — Discovery provider framework + core providers  ✅ complete (`feat/m2-discovery-framework`)

### Backend
- ☑ `integrations/sources/base.py`: `SourceProvider` protocol, `RawCompany`/`RawJob` DTOs, `DiscoveryContext`, `BaseProvider`
- ☑ `integrations/sources/registry.py`: `@register`, `enabled_providers(settings_map)` from `providers.enabled` / `providers.config`
- ☑ `core/http.py` `PoliteClient`: per-host rate limit, retry/backoff (+ `Retry-After`), robots.txt for HTML fetches, in-run ETag conditional GET, UA/timeout
- ☑ Provider `greenhouse` / `lever` / `ashby` (ATS JSON APIs) — contract tests + fixtures
- ☑ Provider `yc` (yc-oss dataset, tag/batch filter, cross-tag dedupe) — contract test + fixture
- ☑ Provider `rss` (feedparser) — contract test + fixture
- ☑ Provider `careers_page` (heuristic + per-domain CSS override) — contract tests + fixture
- ☑ Provider `vc_portfolio` (config-driven CSS / JSON extractors) — contract test + fixture
- ☑ Job classifier reused from M1 (`domains/jobs/classification.py`); LLM assist dropped
- ☑ `pipelines/base.py`: `RunTracker` (owns run + stage_runs), partial-failure tolerance, cooperative cancel
- ☑ `pipelines/discovery.py`: async fan-out → normalize → dedup (reuse `core/dedup`) → score → upsert companies / jobs / `company_sources` (ADR-023)
- ☑ `domains/companies/scoring.py`: deterministic weighted score → `discovery_score` + `priority`
- ☑ `CompanyService.ingest` / `JobService.ingest`: upsert semantics for the pipeline
- ☑ Endpoints: `POST /pipeline/stages/discovery:run`, `GET /pipeline/runs`, `GET /pipeline/runs/{id}`, `POST /pipeline/runs/{id}/cancel`, `GET/PATCH /pipeline/providers`
- ☑ Migration `0004_pipeline_runs`
- ☑ CLI: `python -m app.cli pipeline run discovery [--providers a,b]`
- ☑ Celery `workers.run_discovery_task` (session-factory seam for tests)

### Automation
- ☑ Workflow `10-daily-discovery.json`: cron 09:00 → `discovery:run` → poll loop → branch on status / `companies_new` → alert on failure
- ☑ HTTP-node retry (max 3, backoff) + `stopAndError` alert node

### Frontend
- ☑ Providers admin page (`/providers`): list, enable/disable toggle, JSON config editor, last-run status
- ☑ Discovery runs view (`/discovery`): run list, per-run stage drill-down, auto-refresh while running, "Run discovery now"
- ☑ Company list gains `source` + `discovery_score` columns

### Data/DB
- ☑ Migration: `pipeline_runs`, `stage_runs` (reversible; no drift)
- ☑ Seed: default enabled providers already in `settings/defaults.py` (M1)

### Docs
- ☑ `docs/providers/` — one page per provider (endpoint, auth, quirks, fixture source)
- ☑ ARCHITECTURE / API_SPEC / DATABASE / ROADMAP / CHANGELOG updated; ADR-023 (async/sync split), ADR-024 (robots policy)

---

## M3 — AI company research  ✅ complete (`feat/m3-ai-company-research`)

### AI
- ☑ `integrations/llm/openai_provider.py`, `openrouter.py` (+ shared `openai_compat.py`) — OpenAI-compatible REST, no SDK (ADR-025)
- ☑ `integrations/llm/router.py`: `LLMRouter` — purpose→model map + transient retry + OpenAI↔OpenRouter fallback; auto `EchoLLMProvider` when keyless / `AI_OFFLINE`
- ☑ `integrations/llm/prompts/`: `research_v1.md`, `why_company_v1.md` (version-suffixed, settings-overridable active version, embedded output schema)
- ☑ Response cache = `AiLedgerService.lookup_cache` on `llm_calls.cache_key` = sha256(prompt_version + normalized context); hit → $0, no new row
- ☑ Cost accounting: `integrations/llm/pricing.py` price table (`ai.model_prices` override) → `cost_usd` on every `llm_calls` row
- ☑ Structured-output validation (`ResearchOutput`/`WhyCompanyOutput` Pydantic, lenient) + one bounded repair retry → `repaired`/`failed`, never a partial record
- ☑ Context builder (`pipelines/research_context.py`): site text + job descriptions + discovery `raw_payload` + optional Google News RSS, all source-attributed, offline-degradable
- ⊘ Separate `why_company` LLM call in the daily stage — folded into the research output (a standalone `regenerate_why_this_company` helper + prompt still exist for M5)

### Backend
- ☑ `domains/research`: `company_research` + `company_research_versions` models, repository, `ResearchService` (save = archive → upsert → promote)
- ☑ `domains/ai`: `llm_calls` model, `LlmCallRepository`, `AiLedgerService` (cache, ledger, budget, spend report)
- ☑ `pipelines/research.py`: select new/stale → context → cache → budget → generate → validate → persist → promote (`status`, `has_internships`, `ai_domains`) → `researched`
- ☑ "Why this company" generated as a research section + `regenerate_why_this_company`
- ☑ AI budget guard: `ai.monthly_budget_usd`; stage halts (`partial` + `stats.halted`) + `sending_auto_paused`-style log (channels: M9)
- ☑ Endpoints: `GET/POST /companies/{id}/research`, `POST /pipeline/stages/research:run`, `GET /analytics/ai-spend`
- ☑ CLI: `python -m app.cli pipeline run research [--company … --force]`; Celery `workers.run_research`

### Automation
- ☑ `10-daily-discovery.json`: `companies_new > 0 → research:run` → poll loop → alert on failure

### Frontend
- ☑ Research tab: 6 sections + "Why this company" + cited sources + model/version/cost/confidence badges + Regenerate (polls the run) + history disclosure
- ☑ AI-spend widget on the dashboard (spend vs budget bar, by-purpose breakdown)

### Data/DB
- ☑ Migration `0005_m3_research`: `llm_calls`, `company_research`, `company_research_versions` (reversible; `alembic check` clean)
- ☑ Seed: `0005` idempotently adds `ai.model_fallback` / `ai.model_prices` / `ai.max_retries` / `ai.research_stale_days` / `ai.research_batch_limit` / `ai.news_lookup_enabled` and updates `ai.model_routing` (adds `why_company`) if untouched

### Docs
- ☑ `docs/prompts.md` — prompt versioning + cache policy
- ☑ ADR-025; ARCHITECTURE / API_SPEC / DATABASE / ROADMAP / CHANGELOG updated; Q6 resolved

---

## M4 — Automated contact discovery + email resolution  ✅ complete (`feat/m4-m5-contact-discovery-outreach`)

### Backend
- ☑ `integrations/contacts/base.py`: `ContactSourceProvider` protocol + registry + DTOs
- ☑ `integrations/contacts/`: `site_pages`, `job_postings` providers (public data only, provenance)
- ☑ `integrations/enrichment/base.py`: `EmailEnrichmentProvider` protocol + registry + DTOs
- ☑ `enrichment/pattern.py`: first/last @ domain pattern generation
- ☑ `enrichment/verify.py`: syntax → MX → optional SMTP `RCPT` probe → status + confidence
- ☑ `enrichment/hunter.py` (fully functional, key-gated), `enrichment/apollo.py` (stub, gated)
- ☑ `domains/contacts` extension: `ContactService.ingest` (classify → dedup → merge candidates → promote verified/public email → score); `record_verification`
- ☑ Email verification → `email_status` (`verified` only when independently verified **or** publicly listed) + `email_confidence`; suppression enforced at write
- ☑ `pipelines/contact_discovery.py` (async fetch / sync persist; `reverify_contact`)
- ☑ Endpoints: `POST /companies/{id}/contacts:discover`, `POST /contacts/{id}/verify-email`, `POST /pipeline/stages/contact-discovery:run`
- ☑ CLI: `pipeline run contact-discovery`; Celery `workers.run_contact_discovery`

### Automation
- ☑ `10-daily-discovery.json`: after research → `contact-discovery:run` → poll loop + alert

### Frontend
- ☑ Contacts tab: email-status + review badges, ranked candidates + provenance disclosure
- ☑ "Discover contacts" button + per-contact "Verify email" on company detail

### AI
- ⊘ Role/seniority classification prompt — deterministic `classify_role` (M1) is sufficient

### Data/DB
- ☑ Migration `0006_m4_contacts_enrichment`: `email_candidates`, `provenance`, `discovery_source`, `review_status`, `discovery_score` on `contacts`; `contacts.*` settings seed (reversible; no drift)

### Docs
- ☑ `docs/compliance.md` — contact-data policy (lawful basis, verify-before-send, suppression, EU/UK review gate, retention, erasure)
- ☑ API_SPEC / DATABASE / ARCHITECTURE / ROADMAP / CHANGELOG updated; ADR-012 → Accepted, ADR-026 (two provider registries), Q1 + Q4 resolved

---

## M5 — Personalized outreach + resume matching + scoring  ✅ complete (`feat/m4-m5-contact-discovery-outreach`)

### Backend
- ☑ Migration `0007_m5_outreach`: `resumes`, `outreach_messages` (`type`/`status` = text + CHECK, ADR-027); partial-unique "one active per (company, contact, type)"; `outreach.*` settings seed + routing merge (reversible; no drift)
- ☑ `integrations/storage`: `ResumeStorage` port + `LocalResumeStorage`; `OutreachService` resume upload / list / delete (guarded if attached to an active message)
- ☑ Resume matcher (`domains/outreach/matcher.py`): deterministic, `ai_domains` + stack + job title → `resumes.key`; fallback `is_default`
- ☑ `pipelines/outreach_gen.py` generator: per-type prompts, inputs = research sections + "why this company" + contact role + profile + projects
- ☑ Personalization scorer (LLM judge, fixed 8-check rubric) → `personalization_score` + `score_breakdown`; sub-threshold → one regeneration, keep the higher score, flag `needs_review`
- ☑ Message lifecycle: draft/approved/rejected/superseded (`sent` reserved for M6); one active per (company, contact, type); regenerate supersedes; follow-ups link via `parent_message_id`
- ☑ Endpoints: `GET /outreach`, `GET/PATCH /outreach/{id}`, `POST /outreach/{id}/regenerate|approve|reject`, `GET/POST/DELETE /resumes`, `POST /pipeline/stages/outreach-gen:run`
- ☑ `pipelines/outreach_gen.py`; CLI `pipeline run outreach-gen`; Celery `workers.run_outreach_gen`

### AI
- ☑ Prompts: `outreach_cold_v1.md`, `outreach_followup_v1.md`, `outreach_linkedin_v1.md`, `personalization_score_v1.md` (+ `EchoLLMProvider` offline coverage)

### Automation
- ☑ `10-daily-discovery.json`: after contact discovery → `outreach-gen:run` → poll loop + alert; drafts wait for manual approval (M6)

### Frontend
- ☑ Resume manager page (`/resumes`): upload, tag, set default, delete
- ☑ Company **Outreach** tab: per-type cards — rendered email, score + per-check breakdown, edit subject/body, regenerate-with-instructions, approve/reject
- ☑ **Outreach** needs-attention list (`/outreach`): low-score drafts, bulk approve/reject

### Docs
- ☑ API_SPEC / DATABASE / ARCHITECTURE / ROADMAP / CHANGELOG updated; ADR-027 (per-type prompts, LLM-judge score, regenerate-once); Q5 resolved

---

## M6 — Email queue + Gmail sending (Manual Approval mode)  ✅ complete (`feat/m6-email-queue-gmail`)

### Backend
- ☑ Migration `0008_m6_email_queue`: `email_queue` + `email_events` (text + CHECK vocab), `oauth_tokens.email_address`; `sending.max_attempts` / `sending.retry_base_seconds` seed
- ☑ `core/crypto` — Fernet encrypt/decrypt (`TOKEN_ENCRYPTION_KEY`); `integrations/gmail` (`GmailClient` port + `GoogleGmailClient` over httpx, `FakeGmailClient`)
- ☑ `domains/email/oauth_service` — consent URL, callback (exchange → encrypt → store, sending-domain check), `get_valid_access_token` (refresh < 10 min to expiry), disconnect/status
- ☑ `domains/email/policy` — pure `SendingPolicy` (global pause, daily/hourly caps, warmup ramp, window in profile tz)
- ☑ `domains/email/service` — the `email_queue` state machine; every transition writes `email_events`
- ☑ `domains/email/dispatcher.run_dispatch` — pause → caps/window → promote cooldowns → per row `FOR UPDATE SKIP LOCKED` → suppression recheck → `sending` (committed) → send → `sent` / backoff retry / `failed`
- ☑ Beat: `drain_email_queue` every 2 min, `refresh_gmail_token` every 30 min
- ☑ Endpoints: `/email-queue` (list, `/{id}` with events + message), `/status`, `:pause` / `:resume`, `/{id}/approve` `/send-now` `/cancel` `/retry`, `PATCH /{id}`; `/gmail/status` `/oauth-url` `/connect` `/disconnect`
- ☑ `/outreach/{id}/approve` enqueues (`scheduled` / `waiting_cooldown`); `/reject` cancels the queue row

### Frontend
- ☑ Send-queue page (`/queue`): tabbed status filters, per-row audit timeline, send-now / retry / cancel
- ☑ Sending-status panel (sent today vs warmup cap, hour vs cap, window, next send) + global emergency stop
- ☑ Gmail connect / disconnect card + `/settings/gmail/callback` OAuth landing page

### Automation
- ☑ `20-sending-monitor.json` — 30-min cron → `/email-queue/status` → alert on `global_paused` / failures (no send orchestration in n8n; ADR-007)
- ⊘ "N awaiting approval" in the daily report — deferred to M10 (the daily report lands there)

### DevOps
- ☑ `TOKEN_ENCRYPTION_KEY` documented in `.env.example` + compose (generate command inline); rotation = re-encrypt

### Docs
- ☑ API_SPEC / DATABASE / ARCHITECTURE / ROADMAP / CHANGELOG updated; ADR-028; Q2 resolved
- ⊘ `docs/deliverability.md` (SPF/DKIM/DMARC checklist, warmup schedule) — M11 hardening; the opt-out line is already in the M5 cold-email prompt

---

## M7 — Bulk Automation mode + company cooldown  ✅ complete (`feat/m7-m8-automation-followups`)

### Backend
- ☑ `plan_slots` (pure): spread `scheduled_for` with randomized gaps across windows, warmup-effective daily cap per day
- ☑ Company serialization in `enqueue` (`company_serialize` reason) + one-per-company `promote_cooldown_rows`; `companies.cooldown_until` bumped on send (M6, retained)
- ☑ Warmup ramp already enforced by `effective_daily_cap` (M6) + honoured by `plan_slots`
- ☑ `BounceService` — contact `bounced` + suppression + row cancel; rolling bounce-rate → `sending.global_paused` + `sending_auto_paused` log
- ☑ `resolve_mode` — `sending.mode_overrides` (`company:` / `priority:`) over `sending.default_mode`
- ☑ Queue-count-conservation asserted in `test_queue_count_conserved_across_promotion`
- ☑ Endpoints: `POST /email-queue:bulk-enqueue` (`dry_run` → schedule preview), `POST /email-queue/reorder`

### Frontend
- ☑ Bulk Automation card on `/queue` — projected-schedule preview → enqueue all
- ☑ Queue reorder via `/reorder` (+ per-row priority PATCH from M6)
- ⊘ Company-detail cooldown badge, sending-settings form — deferred (settings editable via `PATCH /settings`; cooldown visible on `/email-queue`)

### Automation
- ⊘ Daily-report bulk summary — M10 (that's where the daily report lands)

### Docs
- ☑ ADR-029 (bulk extends the dispatcher; serialize-never-drop; bounce auto-pause); Q3 resolved; API/DB/ARCHITECTURE/CHANGELOG updated

---

## M8 — Reply detection, thread tracking, follow-up automation  ✅ complete (`feat/m7-m8-automation-followups`)

### Backend
- ☑ Migration `0009_m7_m8_threads`: `threads` + `inbound_messages` (text + CHECK vocab; follow-up-sweep + unprocessed-inbound indexes; `updated_at` trigger)
- ☑ Gmail adapter: `get_profile` / `list_history` / `list_message_ids` / `get_message` (httpx, no SDK)
- ☑ `pipelines/reply_scan` — poll from `gmail_sync_state.history_id` (fallback `messages.list`), resumable, idempotent on `inbound_messages.gmail_message_id`
- ☑ `domains/threads/classify` — rules-first `is_auto_reply` (OOO) + NDR + intent; `replies.classifier_llm_enabled` gates an advisory LLM pass
- ☑ `ThreadService` — `record_outbound` (dispatcher), `ingest_inbound` (replied → pause company queue + mark cold row `replied` + flag reply draft; NDR → `BounceService`)
- ☑ `pipelines/followups` — reply drafts + due follow-up enqueue (via `EmailQueueService.enqueue`, threaded) + close at max
- ☑ `generate_reply_draft` / `generate_followup` (reuse M3 LLM machinery)
- ☑ Endpoints: `/threads` (list/get/patch), `/threads/{id}/draft-reply|resume-queue|cancel-queue`, `reply-scan:run`, `followups:run`, `GET /analytics/outreach`
- ☑ CLI: `pipeline run reply-scan | followups`; Celery `workers.run_reply_scan` / `run_followups`
- ⊘ Gmail `users.watch` + Pub/Sub + `POST /webhooks/gmail` — deferred; polling is the v1 path (ADR-030)

### AI
- ☑ `reply_draft_v1.md` (+ offline echo stub); `reply_classify` is rules-first (LLM optional, no prompt shipped yet)

### Automation
- ☑ `20-reply-and-followups.json`: 15-min cron → `reply-scan:run` → `followups:run` with poll loops + failure alert

### Frontend
- ☑ Conversations list (status / sentiment / next follow-up) + slide-over timeline (outbound + inbound interleaved)
- ☑ Resume / cancel company queue + "Draft a reply"; 30-day analytics card

### Docs
- ☑ ADR-030 (polling; shared queue↔thread state machine; follow-ups re-enter the queue); API/DB/ARCHITECTURE/CHANGELOG + openapi updated

---

## M9 — Smart notifications ✅ (shipped with M10)

### Backend
- ☑ `core/events.py`: in-process `EventBus` (14 event types, `HIGH_SIGNAL_EVENTS`), leaf module (ADR-031)
- ☑ `app/wiring.py`: register consumers once (FastAPI + Celery)
- ☑ `domains/notifications`: `notifications` table, `NotificationService` (`record` / `deliver_due` / `retry` / `resend` / `send_test`), retry with exponential backoff + `skipped`
- ☑ `integrations/notify/{telegram,discord,email_channel}.py` behind `NotificationProvider` (raw httpx, typed errors)
- ☑ Event → channel routing from `settings["notifications.routes"]` + `default_channels` fallback; `notifications.enabled` master switch; 6 h dedup window
- ☑ Emit events across discovery / contact-discovery / outreach-gen / email.mark_sent / threads.ingest_inbound / threads.patch / followups / bounce / research / Celery failure handlers
- ☑ Beat: `deliver_notifications` (60 s)
- ☑ Endpoints: `GET /notifications`, `POST /notifications:test`, `GET /notifications/{id}`, `POST /notifications/{id}/{retry,resend}`

### Automation
- ☑ n8n workflow-health alerts stay in native nodes (`20-sending-monitor`, `30-daily-report`) — separate from domain events

### Frontend
- ☑ Notifications page (history, status/channel filters, retry, resend, test-notification card)

### Data/DB
- ☑ Migration `0010`: `notifications` + seed `notifications.*` settings

### Docs
- ☑ ROADMAP / TASKS / CHANGELOG / DATABASE / API_SPEC / ARCHITECTURE / DECISIONS (ADR-031) / openapi

---

## M10 — Daily report, weekly analytics, dashboard ✅

### Backend
- ☑ Migration `0010`: `activity_log` (pg_trgm GIN on `search`), `reports` (unique `(kind, period_key)`)
- ☑ `domains/analytics/activity.py`: `record_activity` (event-bus consumer) + `query_timeline` (ILIKE search, base64 cursor)
- ☑ `pipelines/reporting.py`: daily/weekly/monthly aggregation from `activity_log` + dashboard snapshot; Markdown renderer; idempotent upsert on `(kind, period_key)`
- ☑ `AnalyticsService` (read-only): `dashboard`, `funnel`, `activity_series`, `discovery/research/queue/gmail` stats
- ☑ Endpoints: `/dashboard/summary`, `/analytics/{funnel,activity,timeline,discovery,research,queue,gmail,events,export}`, `/reports/{kind}`
- ☑ CSV export (streaming, 8 datasets)
- ☑ New stage `daily-report:run` + Celery task `workers.run_reporting`

### Automation
- ☑ `infra/n8n/30-daily-report.json`: 06:30 cron → `daily-report:run` → poll → alert on failure

### Frontend
- ☑ Rebuilt dashboard: all spec metrics + response funnel + inline-SVG bar/line charts (`components/charts.tsx`, no chart lib)
- ☑ Activity timeline page (full-text search + type filter + cursor paging)
- ☑ CSV export buttons; nav entries
- ☐ Standalone report-viewer page (rendered Markdown) — deferred; `rendered_md` is available via `/reports/{kind}`

### Docs
- ☑ ROADMAP / TASKS / CHANGELOG / DATABASE / API_SPEC / ARCHITECTURE / DECISIONS (ADR-032) / openapi; dashboard math verified against raw counts in `test_analytics_dashboard.py`

---

## M11 — Production hardening ✅

### Backend
- ☑ `core/resilience.py`: `CircuitBreaker` + `retry_async`; wrapped around LLM router, Gmail
  dispatcher, notification channels; state in `all_breakers()` → `/metrics`
- ☑ `dead_letter_tasks` + `DeadLetterService`; `ResilientTask` base (autoretry infra errors,
  `on_failure` → DLQ, `RunCancelled` excluded); allow-listed requeue; `/admin/dead-letters*`
- ☑ `core/ratelimit.py` token-bucket middleware (`/health` exempt); `Idempotency-Key` on every
  `POST /stages/*:run` via one `_trigger()` (stored in the run txn), scoped `(key, method, path)`
- ☑ `pipelines/retention.py` + `retention:run` stage + `run_retention_beat`: activity_log /
  llm_calls / pipeline_runs / raw_payload / notifications / idempotency_keys purge (floored
  windows, `dry_run`); 12-month unengaged-contact hard-delete + `retention` suppression;
  `suppression_list` never touched
- ☑ `domains/ops/gdpr.py`: `GET /gdpr/export`, `POST /gdpr/erase`; per-contact `DELETE
  /contacts/{id}?suppress=true` retained; erasure tested end-to-end
- ☑ `domains/email/compliance.ensure_opt_out_footer` — hard guarantee of an opt-out line per send
- ☑ `MetricsService` — hand-rolled Prometheus text + JSON `/admin/diagnostics`; `/health/ready`
  gains gmail + worker-heartbeat checks
- ☑ Optional OpenTelemetry (`core/observability.py`, `[otel]` extra, `OTEL_ENABLED`)
- ☑ Migration `0011` (ops tables + suppression reason CHECK); `retention.*` settings

### DevOps
- ☑ `infra/deploy.sh` — pull → build → migrate (one-shot) → roll → `/health` gate
- ☑ `infra/n8n/import-workflows.sh` — idempotent import of every workflow via the n8n REST API
- ☑ `infra/n8n/40-retention.json` (03:00 cron); Beat fallback at 03:17
- ☑ `infra/loadtest/` — locustfile (API) + `bench_dispatch.py` (drain / fan-out throughput)
- ☑ Security review of the full branch — **no HIGH/MEDIUM findings** (`docs/SECURITY.md`)

### Frontend
- ☑ `/reports` page (rendered Markdown, dependency-free renderer) — deferred M10 report viewer
- ☑ `/ops` page — diagnostics, circuit-breaker state, dead-letter queue (requeue / discard)
- ☑ Dashboard latest-daily-report card — deferred M10 item
- ☐ Notification routing matrix UI — deferred to v2 (routes are editable via `PATCH /settings`;
  the Notifications page shows current routing + the test-send)

### Docs
- ☑ `docs/DEPLOYMENT.md`, `docs/RUNBOOK.md` (backup/restore, DR, secret rotation),
  `docs/SECURITY.md` (threat model + M11 review), `docs/DELIVERABILITY.md` (SPF/DKIM/DMARC,
  warmup, opt-out)
- ☑ ROADMAP / TASKS / CHANGELOG / DATABASE / API_SPEC / ARCHITECTURE / DECISIONS (ADR-033/034) /
  openapi
- ☑ Tag `v1.0.0`

---

## Post-v1.0.0 — user & deployment documentation

### Docs
- ☑ `GETTING_STARTED.md` — fresh-machine owner setup + operating guide (prerequisites, every
  `.env` var, initial setup, first run, daily usage, troubleshooting, pre-send safety checklist,
  dev-vs-prod, shutdown/backup, zero-to-operational checklist)
- ☑ `README.md` — portfolio-quality rewrite (problem statement, Mermaid diagrams, per-subsystem
  deep dives, milestone table, API/CI/deploy overview, known limitations, v2 roadmap)
- ☑ Root `.env.example` — added the Gmail / readiness / timezone / M11 knobs already consumed by
  `docker-compose.yml` but previously undocumented in the compose template
- ☑ `CHANGELOG.md` — `[Unreleased] · Documentation` entry
- ☐ Capture screenshots into `docs/screenshots/` (dashboard, queue, conversations, ops, activity)

---

## Backlog / Future (M12+) — not scheduled

- ⊘ LinkedIn provider · ⊘ Wellfound provider (behind `provider.experimental`)
- ⊘ Chrome extension (one-click capture → `POST /companies`)
- ⊘ Calendar integration (interview scheduling)
- ⊘ Resume version management UI + subject/template A/B testing
- ⊘ Multi-language outreach
- ⊘ Alumni/referral discovery
- ⊘ ATS resume optimization suggestions
- ⊘ Interview prep generator
- ⊘ Voice daily briefing
- ⊘ Multi-user / RLS migration
