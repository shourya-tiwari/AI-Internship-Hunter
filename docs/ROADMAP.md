# ROADMAP.md

Development roadmap for **AI Internship Hunter**. Foundations first, then one vertical feature
slice per milestone. Each milestone is independently testable and leaves the system in a working,
deployable state.

Status legend: ☐ not started · ◐ in progress · ☑ done. Detailed checklists live in
[`TASKS.md`](./TASKS.md).

---

## Guiding sequencing principles

1. **Walking skeleton before features** — infra, config, DB, auth, CI, and a deployable shell come
   first (M0).
2. **Data model before automation** — companies/contacts/jobs must exist and be manageable by hand
   before anything populates them automatically (M1).
3. **Read before write** — discover and research (safe, reversible) before generating and sending
   outreach (irreversible, account risk).
4. **Manual before autonomous** — manual approval sending (M6) is proven before bulk automation
   (M7).
5. **Every milestone ships** — no milestone leaves `main` broken; each has a demo and a test bar.

---

## Phase A — Foundations

### M0 — Walking skeleton  — ✅ done (`feat/m0-walking-skeleton`)
**Goal:** an empty but deployable system: FastAPI + Postgres + worker + Next.js + n8n all boot,
talk to each other, and pass CI.

**Scope**
- Monorepo layout (`backend/`, `frontend/`, `infra/`, `docs/`).
- FastAPI app factory, config (`pydantic-settings`), structured logging, `/health*`, problem+json
  error handler, correlation-id middleware.
- SQLAlchemy (sync, ADR-020) + Alembic; baseline migration (extensions + `profile` + `settings`
  + `oauth_tokens` + `gmail_sync_state` tables); seed defaults.
- Auth: pluggable — dev static token now, Supabase JWT verifier ready (`AUTH_MODE=supabase`);
  `GET /me`; service-token dependency for n8n.
- Celery + Redis + Beat containers; a no-op heartbeat task proving the loop.
- Next.js + Tailwind + hand-written shadcn-style primitives; auth login; dashboard shell calling
  `/me` with placeholder metric cards.
- `docker-compose.yml` with all services + bundled Postgres (ADR-021); one n8n "ping backend"
  workflow exported to `infra/n8n/`.
- CI: lint (ruff, mypy, import-linter, eslint), test (pytest, vitest), build images, run
  migrations against a throwaway Postgres, export `docs/openapi.json`.
- `app.cli` skeleton (`python -m app.cli --help`; `db upgrade`; `pipeline` stub).

**Dependencies:** none.

**Scope adjustments (recorded during M0)**
- The Supabase *project* is not provisioned here; dev and CI run on local/containerized Postgres.
  Supabase drops in via `DATABASE_URL` + `AUTH_MODE=supabase` with no code change. (ADR-021, Q2.)
- The default `docker compose` stack is 8 services (adds bundled `db` + one-shot `migrate`); prod
  omits `db` and runs migrations as a release step. (ADR-021.)

**Completion criteria**
- `docker compose up` → stack healthy; `/api/v1/health/ready` reports `ready: true`.
- CI passes on a PR; images build. *(runs on first push of the branch)*
- Signing in to the UI shows the placeholder dashboard.
- n8n workflow hits `/api/v1/health` on a 5-min cron and succeeds.
- `pytest` green (21 tests) and `ruff` / `mypy` / `lint-imports` clean, offline (no network, no n8n).

---

## Phase B — Data core

### M1 — Companies, contacts, jobs (manual)  — ✅ done (`feat/m1-manual-data-foundation`)
**Goal:** full CRUD + manual entry + deduplication for the core entities, visible in the UI.

**Scope**
- Models/migrations: `companies`, `company_sources`, `jobs`, `contacts`, `suppression_list`
  (migration `0003_m1_core_entities`).
- Repositories + services + routers for companies/jobs/contacts (list/filter/sort/paginate, get,
  create, patch, delete).
- **Dedup service** (`core/dedup`): domain normalization (tldextract, offline), fuzzy name match
  (pg_trgm), LinkedIn-URL match, contact name+company match, model-agnostic `DuplicateMatcher`.
  Reusable by discovery (M2).
- Deterministic role classification (contacts) and internship / early-career classification (jobs).
- UI: companies / contacts / jobs list pages (filters, search, sort, pagination, CRUD dialogs);
  company detail with Overview / Jobs / Contacts tabs; live dashboard counts.

**Dependencies:** M0.

**Scope adjustments (recorded during M1 — ADR-022)**
- `applications` + `application_stage_history` + pipeline board → deferred (no data until M5+).
- Company scoring rubric → deferred to M2 (`discovery_score` column exists).
- `core/events.py` event bus → deferred until its first consumer.
- `company_sources` and `suppression_list` tables brought forward (cheap, needed soon).

**Completion criteria**
- ☑ Add a company by hand → appears in list; a near-duplicate (same domain / LinkedIn / fuzzy
  name) returns `409` with the existing id.
- ☑ Add contacts to a company; role auto-classified into `role_category` + `is_decision_maker`.
- ☑ Filter companies by `ai_domain` / `priority` / `status`; jobs by `is_internship`; sort +
  paginate all three.
- ☑ Unit tests for dedup edge cases (subdomains, `www`, trailing slash, port, casing, `co.uk`,
  accented names); 114 backend tests pass; ruff / mypy --strict / import-linter clean.

---

## Phase C — Discovery

### M2 — Discovery provider framework + core providers  — ✅ done (`feat/m2-discovery-framework`)
**Goal:** a scheduled n8n workflow that ingests companies + jobs from structured sources, with
zero duplicates.

**Scope**
- `SourceProvider` protocol, provider `registry`, polite base HTTP client (rate limit, backoff,
  robots.txt, ETag cache).
- Providers: `greenhouse`, `lever`, `ashby`, `yc`, `rss`, `careers_page` (heuristic +
  per-domain overrides), `vc_portfolio` (config-driven, ship 2–3 funds).
- `pipelines/discovery.py`: fan-out → normalize → dedup → score → persist; per-provider
  `stage_runs`; partial-failure tolerance.
- Job classifier: `is_internship` / `is_early_career` from title + description (rules, optional
  cheap LLM assist).
- Endpoints: `POST /pipeline/stages/discovery:run`, `GET /pipeline/runs*`,
  `GET/PATCH /pipeline/providers*`.
- n8n workflow `daily-discovery`: cron 09:00 → trigger → poll → branch on `stats.new`.
- UI: providers admin page (enable/disable, config, last-run stats); discovery run history.

**Dependencies:** M1 (entities + dedup).

**Delivered as built**
- `PoliteClient`, provider protocol + registry, 7 providers (greenhouse/lever/ashby/yc/rss/
  careers_page/vc_portfolio), deterministic scoring engine, `pipelines/discovery` (async
  fetch / sync persist — ADR-023), migration `0004`, pipeline API + Celery task + CLI,
  `10-daily-discovery` n8n workflow, Providers + Discovery UI pages, company-list score/source
  columns. Job classification reuses M1's rules (LLM assist dropped).

**Completion criteria**
- ☑ `discovery:run` / `app.cli pipeline run discovery` ingests companies + internship jobs
  (verified against fixtures; real sources reachable once boards are configured in Providers).
- ☑ Re-running creates **0** new rows — `test_second_run_deduplicates`
  (`companies_new == 0`, `skipped_dupe` accounts for known jobs).
- ☑ One provider throwing → run is `partial`, that `stage_run` is `failed` with a message —
  `test_one_failing_provider_yields_partial_run`.
- ☑ n8n `10-daily-discovery` triggers `discovery:run`, polls `runs/{id}`, branches on
  status / `companies_new`, alerts on failure.
- ☑ Provider contract tests pass against recorded fixtures, no network (`httpx.MockTransport`).

---

## Phase D — Research

### M3 — AI company research  — ✅ done (`feat/m3-ai-company-research`)
**Goal:** every discovered company gets structured, grounded research + a "Why this company"
brief, with cost tracked and caching in place.

**Scope**
- `LLMProvider` abstraction, `router.py` (OpenAI ↔ OpenRouter, model-per-task, fallback).
- Versioned prompt templates; `llm_calls` ledger + response cache (`cache_key`).
- Context builder: fetch site text + job descriptions + light news lookup, pass with source URLs.
- `pipelines/research.py`: select companies needing research (new or stale), generate, validate
  (Pydantic + one repair retry), persist `company_research` (+ `company_research_versions`),
  promote hot fields (stack, ai_domains) to `companies`.
- "Why this company" generator (subset prompt, bullets).
- Monthly AI budget guard in `settings`; stage refuses when exceeded, notifies.
- Endpoints: `POST /companies/{id}/research`, `GET /companies/{id}/research`,
  `POST /pipeline/stages/research:run`, `GET /analytics/ai-spend`.
- n8n: extend `daily-discovery` → on new companies, call `research:run`.
- UI: research tab renders the structured sections + sources + regenerate button; AI-spend widget.

**Dependencies:** M2.

**Delivered as built**
- `integrations/llm` (`LLMProvider` adapters over OpenAI-compatible REST — no SDK,
  ADR-025 — `router.py` with task routing + fallback, `pricing.py`, `EchoLLMProvider` for
  offline/CI, versioned `prompts/`), `domains/ai` (`llm_calls` cache + cost ledger + budget),
  `domains/research` (`company_research` + `_versions`, promote hot fields), the
  `pipelines/research` stage + `research_context` grounding builder, migration `0005`,
  `/companies/{id}/research` + `/pipeline/stages/research:run` + `/analytics/ai-spend`, a Celery
  task + CLI, n8n discovery→research chaining, and the Research tab + AI-spend widget.
- The "Why this company" brief is a section of the research output (one call), with a standalone
  `regenerate_why_this_company` helper kept for M5. Budget-exceeded logs a
  `sending_auto_paused`-style event; real Telegram/Discord delivery is M9.

**Completion criteria**
- ☑ Trigger research on a company → valid structured record stored, sources populated
  (`test_generates_and_persists_research`).
- ☑ Re-trigger without changes → **cache hit**, `cost_usd` not incremented, no new `llm_calls`
  row (`test_cache_hit_on_rerun_costs_zero`).
- ☑ Malformed model output → repaired, or the stage item `failed` with **no** partial record
  (`test_malformed_output_fails_item_without_partial_row`, `test_repair_retry_recovers`).
- ☑ Budget cap set low → stage halts (`partial` + `stats.halted`) and emits a
  `sending_auto_paused`-style signal (`test_budget_exceeded_halts_batch`).

---

## Phase E — Contacts

### M4 — Automated contact discovery + email resolution  — ✅ done (`feat/m4-m5-contact-discovery-outreach`)
**Goal:** for a researched company, find engineering decision-makers and resolve/verify a
contactable email.

**Scope**
- Enrichment adapters behind `EnrichmentProvider`: `pattern_guess` (first/last @ domain patterns
  + MX/SMTP check), optional `hunter`, optional `apollo` (config-gated).
- Contact discovery pipeline: gather candidates (careers/about/team pages, job postings, public
  sources), classify `role_category` + `seniority`, score, dedup, persist.
- Email verification: syntax → MX → SMTP probe (where safe) → `email_status`
  (`guessed`/`verified`/`risky`/`bounced`) + confidence.
- Suppression-list enforcement at write time.
- Endpoints: `POST /companies/{id}/contacts:discover`, `POST /contacts/{id}/verify-email`,
  `POST /pipeline/stages/contact-discovery:run`.
- n8n: `daily-discovery` → after research, `contact-discovery:run`.
- UI: contacts tab shows confidence + email status badges; manual override.

**Dependencies:** M3 (needs company domain + research context for prioritization).

**Delivered as built**
- Two provider registries (ADR-026): `integrations/contacts` (`site_pages`, `job_postings` —
  public pages / JD text) ⟂ `integrations/enrichment` (`pattern`, `hunter` key-gated, `apollo`
  stub) + `verify.py` (syntax → MX → optional SMTP `RCPT`). `pipelines/contact_discovery`
  (async fetch / sync persist), `ContactService.ingest`, migration `0006`, the 3 endpoints +
  Celery + CLI, n8n research→contacts chaining, Contacts-tab UI.
- **Compliance-first (Q1 / ADR-012 / `docs/compliance.md`)**: public data only, no guessed
  email ever promoted (verified-or-public), suppression at write, EU/UK `review_required`
  gate, opt-out line required downstream, 12-month retention.

**Completion criteria**
- ☑ Contact discovery finds + categorises decision-makers from public pages / JDs
  (`test_discovers_decision_maker_and_promotes_verified_email`).
- ☑ Pattern/enrichment emails get an MX/SMTP verification pass + confidence; only verified or
  publicly-listed addresses are promoted (`test_unverified_guess_is_not_promoted`).
- ☑ A suppressed domain yields the contact but **no** eligible email
  (`test_suppressed_domain_yields_contact_but_no_email`).
- ☑ EU/UK company → contacts held `review_required`, company not auto-`ready`
  (`test_eu_company_contacts_flagged_for_review`).
- ☑ GDPR: `DELETE /contacts/{id}?suppress=true` hard-erases + suppresses (M1 behaviour, retained).

---

## Phase F — Outreach generation

### M5 — Personalized outreach + resume matching + scoring  — ✅ done (`feat/m4-m5-contact-discovery-outreach`)
**Goal:** generate cold email, LinkedIn request, and follow-ups for a contact, with the best
resume attached and a personalization score.

**Scope**
- `resumes` table + upload endpoints + Supabase Storage.
- Resume matcher: company `ai_domains`/stack + job → resume `key` (fallback = default).
- Outreach generator: inputs = research + "why this company" + contact role + profile + projects;
  outputs typed per `outreach_type`; prompt-versioned.
- Personalization scorer (LLM-as-judge, fixed rubric) → `personalization_score` +
  `score_breakdown`; below threshold flags for regeneration.
- `outreach_messages` lifecycle (`draft`/`approved`/`rejected`/`superseded`); one active per
  `(company, contact, type)`; regenerate supersedes.
- Endpoints: `/outreach*`, `/resumes*`, `POST /pipeline/stages/outreach-gen:run`.
- n8n: pipeline tail → `outreach-gen:run` for `ready` companies with eligible contacts.
- UI: review screen — rendered email, score with per-check breakdown, edit body, change resume,
  regenerate with instructions.

**Dependencies:** M3, M4.

**Delivered as built**
- `domains/outreach` (`resumes` + `outreach_messages`, `OutreachService`), deterministic
  `matcher.py` (no AI), 4 versioned prompts + offline echo, `pipelines/outreach_gen.py`
  (generate → LLM-judge score → regenerate-once → match resume → persist) reusing the M3
  router / cache / ledger / budget, `integrations/storage` (`LocalResumeStorage`), migration
  `0007`, the `/outreach*` + `/resumes*` + `outreach-gen:run` API + Celery + CLI, n8n
  contacts→outreach chaining, and the Outreach tab + Resumes page + needs-attention list.
- `regenerate` is **synchronous** (one LLM call + score), mirroring `verify-email`, rather than
  a pollable run — see the PR notes.

**Completion criteria**
- ☑ Generate a full set (cold + LinkedIn + 2 follow-ups) for a contact; follow-ups link to the
  cold email via `parent_message_id` (`test_generates_full_set_for_a_ready_company`).
- ☑ Resume auto-selected from `ai_domains` + stack + job title; `general`/default fallback
  (`test_resume_matcher.py`).
- ☑ Editing the body flags `edited_by_user`; regenerate supersedes the prior draft, history
  kept in `generations` (`test_regenerate_message_supersedes_prior`).
- ☑ Sub-threshold draft regenerates once and is flagged `needs_review`
  (`test_low_score_regenerates_once_and_flags_needs_review`); budget cap halts the batch
  (`test_budget_exceeded_halts_the_batch`); re-run is a $0 cache hit
  (`test_rerun_hits_cache_and_costs_nothing`).

---

## Phase G — Sending

### M6 — Email queue + Gmail sending (Manual Approval mode)  — ✅ done (`feat/m6-email-queue-gmail`)
**Goal:** approve a drafted email in the UI and have it sent via Gmail on a safe schedule, fully
audited. Manual mode is the default.

**Scope**
- Gmail OAuth connect flow; `oauth_tokens` (encrypted); token refresh.
- `email_queue` + `email_events`; state machine in `domains/email/service.py`.
- Dispatcher (`drain_email_queue` Beat task): global pause → caps → sending window → due rows →
  row lock → suppression recheck → Gmail send (with resume attachment) → events → `sent`; retry
  with backoff → `failed`.
- Safety config in `settings` (`daily_cap`, `hourly_cap`, `window`, `global_paused`).
- Endpoints: `/email-queue*` (approve, send-now, cancel, reschedule, pause/resume, status).
- n8n: no send orchestration (Beat owns it); n8n only surfaces "N items waiting approval" in the
  daily report.
- UI: approval queue, per-item audit timeline, global pause switch, "send now".

**Dependencies:** M5.

**Delivered as built** (ADR-028)
- `integrations/gmail` (REST + OAuth2 over httpx, no SDK; `FakeGmailClient`), `core/crypto`
  (Fernet token encryption), `domains/email` (`OAuthTokenService`, pure `SendingPolicy`, the
  `email_queue` state machine, `dispatcher.run_dispatch`), migration `0008`, Beat tasks
  `drain_email_queue` (2 min) + `refresh_gmail_token` (30 min), the `/email-queue*` + `/gmail*`
  API, `/outreach/{id}/approve` now enqueues, the Send-queue UI + Gmail connect + OAuth callback
  page, and `20-sending-monitor` n8n.
- **Q2 resolved:** dedicated Google Workspace sending domain (`GMAIL_SENDING_DOMAIN`), validated
  at connect + enqueue.

**Completion criteria**
- ☑ Approve → `email_queue` row `scheduled`; the dispatcher sends it in-window respecting caps;
  `email_events` shows `queued → scheduled → sending → sent`; `gmail_message_id`/`thread_id` +
  `sent_at` recorded; `companies.cooldown_until` bumped
  (`test_sends_a_due_row_and_records_the_trail`).
- ☑ `email-queue:pause` stops all sending immediately (`test_global_pause_sends_nothing`);
  `:resume` continues.
- ☑ Outside the window → `waiting_cooldown(window)`, not sent
  (`test_outside_window_defers_to_cooldown`).
- ☑ Gmail transient failure → backoff retry, then `failed` with `last_error` after
  `max_attempts`; the `sending` lock + immediate commit means no duplicate send
  (`test_transient_failure_retries_with_backoff_then_fails`).
- ☑ `send-now` bypasses window/caps/cooldown (`test_force_send_bypasses_window`) but not global
  pause or suppression (`test_suppressed_recipient_is_cancelled_before_send`).
- ☑ Token is Fernet ciphertext at rest and auto-refreshes near expiry
  (`test_connect_stores_encrypted_tokens`, `test_get_valid_access_token_refreshes_when_expiring`).

---

### M7 — Bulk Automation mode + company cooldown  — ✅ done (`feat/m7-m8-automation-followups`)
**Goal:** opt-in bulk outreach that schedules many emails responsibly — randomized timing, caps,
one contact per company per cooldown, never dropping anything.

**Scope**
- `mode = bulk` path: on enqueue, spread `scheduled_for` across upcoming windows with random gaps
  (`min_gap_seconds`..`max_gap_seconds`); enforce `per_company_cooldown_days` so siblings go to
  `waiting_cooldown`.
- `companies.cooldown_until` + recompute job; cooldown never discards, only delays.
- Warmup ramp for `daily_cap`.
- Bounce/spam signal handling: bounce → contact `bounced` + suppression; rolling bounce-rate over
  threshold → auto global pause + notify.
- `settings.outreach.default_mode` (default `manual`); per-company/priority mode override.
- UI: bulk enqueue action with a preview of the projected send schedule; cooldown visibility on
  the company; queue reorder.

**Dependencies:** M6.

**Delivered as built** (ADR-029)
- Pure `plan_slots` scheduler, `resolve_mode` (`sending.mode_overrides`), company serialization in
  `enqueue` + one-per-company `promote_cooldown_rows`, `BounceService` (suppress + cancel +
  rolling-rate auto-pause), `POST /email-queue:bulk-enqueue` (+ `dry_run` preview) + `/reorder`,
  the Bulk Automation card on `/queue`. Bulk reuses the M6 Beat dispatcher — no second loop.
- **Q3 resolved:** keep the Gmail API for v1 (threading + replies are free).

**Completion criteria**
- ☑ Bulk-enqueue across companies → sends spread with random gaps, within caps, one active send
  per company; siblings sit in `waiting_cooldown(company_serialize)` and auto-promote one per
  window (`test_bulk_enqueue_spreads_and_serializes_siblings`, `test_bulk_scheduler`).
- ☑ Simulated bounce → contact `bounced` + suppression + rows cancelled
  (`test_bounce_suppresses_cancels_and_marks_contact`); rolling rate over threshold → global
  pause (`test_rolling_bounce_rate_trips_global_pause`).
- ☑ Emergency stop halts the dispatcher immediately (M6, retained); resume nudges it.
- ☑ **No email dropped for cooldown** — `test_queue_count_conserved_across_promotion` asserts
  the queue-row count is unchanged across a send + promotion cycle.

---

## Phase H — Replies & follow-ups

### M8 — Reply detection, thread tracking, follow-up automation  — ✅ done (`feat/m7-m8-automation-followups`)
**Goal:** inbound replies are detected, classified, and drive status + follow-up behavior;
follow-ups stop on a real reply; a company reply pauses that company's queue.

**Scope**
- Gmail `users.watch` + Pub/Sub → `/webhooks/gmail` → `sync_gmail_history` (Celery); polling
  fallback; watch renewal in Beat.
- `threads` + `inbound_messages`; thread↔queue matching by `gmail_thread_id`.
- Intent classifier (rules first, cheap LLM) + `is_auto_reply` (OOO) detection.
- Follow-up scheduler: `follow_up_1`/`follow_up_2` at configured gaps only if no genuine reply and
  under `max_followups`; generated follow-ups re-enter `email_queue`.
- Reply-aware sequencing: genuine inbound on a company → that company's non-terminal queue rows →
  `waiting_cooldown(reply_pause)` + `PositiveReply`/`QueuePausedByReply` notification with
  resume/cancel actions.
- Reply draft generation (`reply_draft`) on positive/question intent.
- Endpoints: `/threads*`, `reply-scan:run`, `followups:run`.
- n8n: 15-min `reply-scan` (if Pub/Sub off) + `followups` sweep.
- UI: conversations view, thread timeline, resume/cancel queue, reply-draft review.

**Dependencies:** M6 (M7 recommended).

**Delivered as built** (ADR-030)
- `domains/threads` (`threads` + `inbound_messages`, `ThreadService`, rules-first `classify`),
  Gmail adapter inbox reads, `pipelines/reply_scan` (polling, resumable, idempotent) +
  `pipelines/followups` (reply drafts + follow-up enqueue + thread close), the `email_queue`
  reply/close transitions, `/threads*` API + `GET /analytics/outreach`, `reply_draft_v1` prompt,
  n8n `20-reply-and-followups`, the Conversations UI.
- **Polling only** — Gmail `users.watch` + Pub/Sub is deferred behind the same port. Notification
  delivery (Telegram/Discord) is M9; the pause emits a `queue_paused_by_reply` event now.

**Completion criteria**
- ☑ Genuine inbound on a sent thread → thread `replied`, `next_followup_at` cleared, the
  company's non-terminal queue rows → `waiting_cooldown(reply_pause)`, cold row `sent → replied`,
  reply draft flagged (`test_genuine_reply_pauses_queue_and_marks_thread`).
- ☑ OOO auto-reply → recorded `is_auto_reply`, no pause, thread stays `awaiting_reply`
  (`test_out_of_office_does_not_pause`); NDR → bounce + thread `closed(bounced)`
  (`test_ndr_records_bounce_and_closes_thread`).
- ☑ No reply after the gap → `follow_up_1` enqueued, `followups_sent`/timer advance
  (`test_followups_enqueues_due_and_advances_timer`); after max → thread `closed(max_followups)`,
  cold row `closed` (`test_thread_closes_after_max_followups`).
- ☑ `POST /threads/{id}/resume-queue` moves `reply_pause` rows back to `scheduled`
  (`test_resume_and_cancel_queue`). Reply-scan is idempotent + resumable
  (`test_reply_scan_is_idempotent`).

---

## Phase I — Notifications & reporting

### M9 — Smart notifications ✅ (shipped with M10)
**Goal:** the user is proactively notified of the events that matter, on Telegram/Discord/email.

**As built:** in-process `EventBus` (`app/core/events.py`, ADR-031) with 14 event types; consumers
registered once in `app/wiring.py` (FastAPI + Celery). `notifications` table + `NotificationService`;
`integrations/notify/{telegram,discord,email_channel}` over raw httpx behind `NotificationProvider`.
Routing matrix in `settings["notifications.routes"]` (per-event → channels) with a
`notifications.default_channels` fallback for `HIGH_SIGNAL_EVENTS`. `record` writes one `pending`
row per channel in the emitter's transaction; a Beat loop `deliver_notifications` (60 s) sends with
exponential backoff (`retrying` → `failed` at `max_attempts`), `skipped` when a channel is
unconfigured. 6 h payload-`dedup` window. Endpoints: `GET /notifications`, `POST /notifications:test`,
`GET /notifications/{id}`, `POST /notifications/{id}/{retry,resend}`. UI: Notifications page
(filters, retry, resend, test). n8n keeps only its workflow-health alerts.

**Scope**
- Domain event bus; `notifications` table; `notify/*` adapters (telegram, discord, email_channel)
  with retry.
- Event → channel routing configurable in `settings`; per-event toggles.
- Events: `internship_discovered`, `new_company` (high priority only), `engineering_contact_found`,
  `work_email_found`, `followup_due`, `interview_scheduled`, `positive_reply`,
  `queue_paused_by_reply`, `sending_auto_paused`.
- Endpoints: `/notifications*`, `/notifications:test`.
- n8n handles workflow-health alerts via its own nodes (separate from domain events).

**Dependencies:** M8 for the richest events; can start after M2.

**Completion criteria**
- Each event type delivers to its configured channel(s); toggles respected.
- Delivery failure retries then marks `failed`; visible in `/notifications`.
- `notifications:test` posts to each channel.

---

### M10 — Daily intelligence report, weekly analytics, dashboard ✅
**Goal:** the morning report, the Sunday analytics rollup, and a dashboard that matches the spec's
Feature 8.

**As built (ADR-032):** `activity_log` table (event bus's 2nd consumer, `record_activity`; pg_trgm
GIN index on a lowercased `search` column) powers the searchable timeline
(`GET /analytics/timeline`, base64 cursor). `reports` table (idempotent on `(kind, period_key)`);
`pipelines/reporting.py` renders daily/weekly/monthly Markdown; `daily-report:run` stage + Celery
task + `30-daily-report.json` n8n cron. `AnalyticsService` (read-only, counts over the live tables —
numbers reconcile by construction): `/dashboard/summary`, `/analytics/{funnel,activity,timeline,
discovery,research,queue,gmail,events}`, `/reports/{kind}`, `/analytics/export` (streaming CSV, 8
datasets). Old `/analytics/{ai-spend,outreach}` kept. UI: rebuilt dashboard (all spec metrics +
inline-SVG bar/line/funnel charts), Activity timeline page, CSV export buttons.

**Scope**
- `daily_reports` / `weekly_reports` (idempotent on period key); markdown renderer.
- `pipelines/reporting.py`: aggregate the day's discovery/contacts/emails/replies/interviews;
  weekly adds reply/interview/offer rates, best subject line, best template, top converting
  category, follow-up + prioritize lists.
- Dashboard aggregates: `/dashboard/summary`, `/analytics/funnel`, `/analytics/weekly`,
  `/analytics/ai-spend`.
- n8n: `daily-report` at end of the morning workflow; `weekly-analytics` Sunday.
- UI: dashboard (companies/contacts/emails/interviews/rates), funnel chart, report viewer.

**Dependencies:** M2–M8 (needs real pipeline data to aggregate).

**Completion criteria**
- Daily report generated once per day, delivered via notifications, viewable in UI; re-run same
  day does not duplicate.
- Weekly report shows all spec'd metrics with correct math against seeded data.
- Dashboard numbers reconcile with raw table counts.

---

## Phase J — Hardening & release

### M11 — Production hardening ✅
**Goal:** the system is resilient, compliant, observable, and deployable by one command.

**As built (ADR-033 / ADR-034):** `core/resilience.py` circuit breaker + `retry_async` on the LLM
router / Gmail dispatcher / notification channels; `dead_letter_tasks` + `ResilientTask` (autoretry
infra errors → `on_failure` → DLQ, allow-listed requeue) + `/admin/dead-letters*` + `/ops` UI;
`idempotency_keys` replay on every `POST /stages/*:run` (stored in the run's txn);
`pipelines/retention.py` + `retention:run` stage + `40-retention` cron (activity_log / llm_calls /
raw_payload / pipeline_runs / notifications / idempotency_keys purge, floored windows, `dry_run`) +
12-month unengaged-contact hard-delete-and-suppress; `GET /gdpr/export` + `POST /gdpr/erase`;
`domains/email/compliance.ensure_opt_out_footer` guarantees an opt-out line on every send;
hand-rolled `/metrics` (Prometheus) + `/admin/diagnostics`; `/health/ready` gains gmail + worker
checks; optional OpenTelemetry (`[otel]` extra, `OTEL_ENABLED`); token-bucket API rate limiter;
`infra/deploy.sh` (one-command build→migrate→roll→health-gate), `infra/n8n/import-workflows.sh`,
`infra/loadtest/`. Migration `0011`. Docs: `DEPLOYMENT.md`, `RUNBOOK.md`, `SECURITY.md`,
`DELIVERABILITY.md`. **Security review: no HIGH/MEDIUM findings.**

**Scope**
- Retry/backoff/circuit-breaker audit on every external call; dead-letter for exhausted Celery
  tasks + a requeue tool.
- Rate limiting on the API; `Idempotency-Key` coverage verified.
- GDPR: data-retention purge job (stale un-engaged contacts, capped `raw_payload`), erasure test.
- Deliverability: SPF/DKIM/DMARC checklist, warmup schedule doc, unsubscribe/opt-out line in
  templates, suppression enforcement test.
- Observability: OpenTelemetry export, dashboards for queue depth / send rate / AI spend / error
  rate; alerts.
- Backups (Supabase PITR), disaster-recovery runbook, secret rotation doc.
- Load test the dispatcher + discovery fan-out; security review (`/security-review`).
- One-command deploy (compose + migration release step) to Railway/VPS; n8n workflow import
  automation.

**Dependencies:** M0–M10.

**Completion criteria**
- Kill Redis mid-run → system recovers, no lost/duplicated sends.
- Erasure request removes all trace of a contact within the SLA.
- Security review has no unresolved high findings.
- Fresh environment brought up + seeded + first discovery run green from a single documented
  command sequence.

---

## Phase K — Future (post-v1, behind the same interfaces)

Not scheduled. Each is additive and must not require core changes.

- LinkedIn / Wellfound discovery providers (if a compliant path exists).
- Chrome extension for one-click company capture (`POST /companies`).
- Calendar integration for interview scheduling.
- Resume version management UI + A/B testing of templates/subject lines.
- Multi-language outreach.
- Referral discovery via alumni networks.
- ATS resume-optimization suggestions.
- Interview prep generator per company/role.
- Voice briefing of the daily report.
- Multi-user / multi-tenant (adds `user_id` + RLS) — only if the project is ever shared.

---

## Milestone dependency graph

```
M0 → M1 → M2 → M3 → M4 → M5 → M6 → M7
                          M6 → M8 → M10
                     M2 ┄→ M9  (richer after M8)
          M3..M8 → M10
M0..M10 → M11
M2/M11 → M12 (future providers)
```

## Definition of Done (every milestone)

- Code merged to `main`, CI green, images build.
- Unit + integration tests for the new slice; external integrations faked in CI.
- Docs updated in the **same PR**: `TASKS.md` boxes checked, `ARCHITECTURE.md` / `DATABASE.md` /
  `API_SPEC.md` reflect reality, a new `DECISIONS.md` ADR if a non-trivial choice was made.
- Manual demo of the completion criteria recorded (screenshots or a short note in the PR).
- `docker compose up` from clean still works.
