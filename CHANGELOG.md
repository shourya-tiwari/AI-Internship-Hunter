# Changelog

All notable changes to **AI Internship Hunter**. Milestone-based (see
[`docs/ROADMAP.md`](docs/ROADMAP.md)). Newest first.

The format loosely follows [Keep a Changelog](https://keepachangelog.com/). This project has
no public release cadence yet; each milestone lands on `main` behind a PR.

## [Unreleased]

### Tooling & fixes

**Added**
- **`start.ps1` / `start.sh`** — one-command launcher for the Docker Compose stack:
  checks Docker is running, bootstraps `.env` from `.env.example` and
  auto-generates `DEV_OWNER_TOKEN` / `SERVICE_TOKEN` / `TOKEN_ENCRYPTION_KEY`,
  builds + starts every service, polls `/health`, and prints the URLs + login
  token. `-Down`/`--down`, `-Logs`/`--logs`, `-Reset`/`--reset`, `-Foreground`/
  `--foreground` flags included.
- **`.dockerignore`** (root) — `infra/docker-compose.yml`'s build `context` is the
  repo root for every image; with no `.dockerignore`, `frontend/node_modules`
  (600MB+) was being shipped to the Docker daemon on **every** build. Excludes
  `node_modules`, `.next`, Python caches/venvs, `.git`, and `.env*`.
- **`WEB_PORT`** env var (`.env.example`, `docker-compose.yml`) — makes the
  frontend's published host port configurable (default `3000`) instead of
  hardcoded, for when another project already holds that port.

**Fixed**
- **`docker compose -f infra/docker-compose.yml ...` never loaded the root
  `.env`.** Compose resolves `${VAR}` interpolation against the *project
  directory* (dirname of the first `-f` path, i.e. `infra/`), not the repo root
  or invocation `cwd`. Every documented command — including `infra/deploy.sh`,
  the project's **production** deploy path — was silently falling back to the
  compose file's insecure defaults (`dev-owner-token`, `dev-service-token`, an
  empty `TOKEN_ENCRYPTION_KEY`) instead of erroring. Fixed by adding
  `--env-file .env` to every documented/scripted invocation
  (`README.md`, `GETTING_STARTED.md`, `start.ps1`, `start.sh`, `infra/deploy.sh`).
- **`infra/Dockerfile.web`** — the Next.js standalone server crashed on every
  container start (`Error: getaddrinfo EAI_AGAIN <container-id>`). Docker
  auto-sets a `HOSTNAME` env var to the container id, which `server.js` then
  tried to DNS-resolve as its bind address. Fixed with `ENV HOSTNAME=0.0.0.0`
  in the runner stage.

### Documentation

**Added**
- **`GETTING_STARTED.md`** — end-to-end owner setup + operating guide: prerequisites (software
  versions, accounts, Google Workspace / Gmail, n8n, Supabase), every `.env` variable (required
  vs optional, where each value comes from), initial setup (clone → secrets → `.env` → Docker or
  local dev → migrations → Gmail OAuth → notifications → AI → n8n → workflow import → sending
  domain + DNS), the first-run sequence, a daily-usage workflow, verification + troubleshooting
  (health / CLI / Docker / logs / n8n / Gmail / DB / AI / notifications / queue), a
  pre-send **safety checklist**, dev-vs-Docker-vs-production, shutdown / restart / backup, and a
  zero-to-operational checkbox list.

**Changed**
- **`README.md`** — rewritten as a portfolio-quality overview: problem statement, capability
  table, Mermaid architecture + pipeline + queue-state-machine diagrams, per-subsystem deep
  dives (LLM / discovery / enrichment / outreach / queue / bulk / replies / event bus /
  analytics / reliability / security), n8n-vs-FastAPI-vs-Celery ownership, tech stack, milestone
  table, quick start, API overview, testing/CI, deployment, an example end-to-end run, v1.0.0
  status, known limitations, and the v2 roadmap.
- **`.env.example`** (root) — added the Gmail block (`TOKEN_ENCRYPTION_KEY`, `GOOGLE_CLIENT_ID`,
  `GOOGLE_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI`, `GMAIL_SENDING_DOMAIN`), `READINESS_CHECKS`,
  `RESUME_STORAGE_DIR`, `GENERIC_TIMEZONE`, and the M11 observability/limit knobs — all already
  consumed by `docker-compose.yml` / `app/core/config.py` but previously undocumented in the
  compose template.

## [1.0.0] — 2026-09-10

First tagged release. M0–M11 complete. See the milestone sections below for the full history;
this entry covers M11 (production hardening).

### M11 — Production hardening (ADR-033 / ADR-034)

**Added**
- **`core/resilience.py`** — `retry_async` (tenacity) + a process-local `CircuitBreaker` (open
  after N consecutive failures, half-open after a cooldown; `count_as_failure` narrows what trips
  it). Wrapped around the LLM router (per provider), the Gmail dispatcher send, and every
  notification channel. State exposed via `all_breakers()`.
- **`dead_letter_tasks`** + `DeadLetterService` (migration `0011`). Pipeline-stage tasks run on
  `ResilientTask`: `autoretry_for` infra errors (`OperationalError`, `DBAPIError`, redis
  connection/timeout) with exponential backoff; `on_failure` → dead-letter row (task + args +
  traceback). `RunCancelled` excluded. Requeue gated by a fixed task-name allow-list.
  `GET/POST/DELETE /admin/dead-letters*`.
- **`idempotency_keys`** + `IdempotencyService`. Every `POST /pipeline/stages/*:run` routes through
  one `_trigger()` that honours an `Idempotency-Key` header — a repeat replays the stored `202`
  without re-triggering; the key is persisted in the same transaction as the `pipeline_runs` row.
  Scoped `(key, method, path)`.
- **`pipelines/retention.py`** + `retention:run` stage + `run_retention_beat` (03:17 UTC fallback)
  + `infra/n8n/40-retention.json` (03:00). Bounded purge of `activity_log` / `llm_calls` /
  `pipeline_runs` past TTL, `company_sources.raw_payload` nulled (row kept), terminal
  `notifications`, `idempotency_keys`, and **unengaged contacts** (no outreach, no thread,
  > `retention.unengaged_contact_days`) hard-deleted + `suppression_list(reason=retention)`.
  Windows floored in code; `dry_run` reports counts only; `suppression_list` never touched.
- **GDPR** — `GET /gdpr/export?email=` (Subject Access Request) and `POST /gdpr/erase`
  (`domains/ops/gdpr.py`); `DELETE /contacts/{id}?suppress=true` retained. New
  `SuppressionReason.RETENTION`; `0011` widens the reason CHECK.
- **`domains/email/compliance.ensure_opt_out_footer`** — appends a plain-text opt-out line in the
  dispatcher if the body has none. No path to send outreach without one.
- **Observability** — `MetricsService`: hand-rolled Prometheus text at `GET /api/v1/metrics`
  (queue depth, send rate, AI spend MTD, notification/pipeline failures, dead-letter depth,
  breaker state) + JSON `GET /admin/diagnostics`. `/health/ready` gains gmail + worker-heartbeat
  checks. Optional OpenTelemetry (`core/observability.py`, `[otel]` extra, `OTEL_ENABLED`) —
  auto-instruments FastAPI / httpx / SQLAlchemy / Celery over OTLP, inert by default.
- **`core/ratelimit.py`** — token-bucket ASGI middleware keyed by bearer token (or client IP),
  `/health` exempt, `429` + `problem+json` + `Retry-After`.
- **Frontend** — `/reports` (rendered Markdown, dependency-free renderer), `/ops` (diagnostics +
  circuit breakers + dead-letter queue with requeue/discard), dashboard latest-daily-report card.
- **Ops** — `infra/deploy.sh` (pull → build → migrate one-shot → roll → `/health` gate),
  `infra/n8n/import-workflows.sh`, `infra/loadtest/` (locust + dispatch/fan-out bench).
- **Docs** — `DEPLOYMENT.md`, `RUNBOOK.md`, `SECURITY.md`, `DELIVERABILITY.md`.
- **Tests** — `test_resilience.py`, `test_ratelimit.py`, `test_ops.py`, `test_retention.py`,
  `test_deliverability.py`. 405+ backend tests.

**Changed**
- Beat schedule gains `retention-purge` (nightly).
- `docs/openapi.json` regenerated.

**Security**
- Full-branch security review — **no HIGH or MEDIUM findings**. Residual note: dead-letter
  tracebacks may capture sensitive strings; owner-only + retention-swept (`docs/SECURITY.md`).

## [Unreleased]

### M9 + M10 — Smart notifications, operator dashboard, activity timeline, reports

**Added**
- **`core/events.py`** (ADR-031) — in-process `EventBus`: `subscribe(name|"*", handler)`,
  `publish(event, session)`. Handlers run **synchronously in the emitter's transaction** and never
  raise (the bus catches + logs). 14 event constants + `HIGH_SIGNAL_EVENTS`. `core` stays a leaf.
- **`app/wiring.py`** — registers the two consumers once; called by the FastAPI factory and the
  Celery app so events from a request *or* a task are both handled.
- **`domains/notifications`** (migration `0010`) — `notifications` table (one row per event ×
  routed channel), `NotificationService`:
  - `record(event)` — routes via `settings["notifications.routes"]` (per-event → channels) with a
    `notifications.default_channels` fallback for `HIGH_SIGNAL_EVENTS`; writes `pending` rows;
    6 h `payload["dedup"]` window.
  - `deliver_due()` — Beat loop `deliver_notifications` (60 s): sends each due row, moves it
    `sent` / `retrying` (exp. backoff, cap 1 h) / `failed` (at `max_attempts`) / `skipped`
    (channel unconfigured). `retry` re-queues, `resend` clones as a fresh `pending` row.
- **`integrations/notify/{telegram,discord,email_channel}`** behind `NotificationProvider` — raw
  `httpx`, no SDKs; typed `NotifyTransient`/`Permanent`/`Config` errors. The email channel takes a
  caller-supplied `GmailSendCtx` so `integrations/notify` never imports `domains/email`.
- **Event emission** wired into: discovery (`internship_discovered`), contact-discovery
  (`engineering_contact_found`, `work_email_found`), outreach-gen (`outreach_generated`,
  `sending_auto_paused` on AI budget), `email/service.mark_sent` (`email_sent`),
  `threads.ingest_inbound` (`positive/question/rejection/referral_reply`, `queue_paused_by_reply`),
  `threads.patch` (`interview_scheduled` when sentiment → `interested`), `followups`
  (`followup_due`), `email/bounce` (`sending_auto_paused`), research (`sending_auto_paused`),
  every Celery stage's failure handler (`pipeline_failed`).
- **`domains/analytics`** (migration `0010`, ADR-032):
  - `activity_log` — event bus's 2nd consumer (`record_activity`, subscribed to `"*"`); lowercased
    `search` column with a **pg_trgm GIN index** backs `GET /analytics/timeline` (ILIKE, base64
    cursor).
  - `AnalyticsService` (read-only — every number is a `COUNT`/`date_trunc` over the live tables):
    `GET /dashboard/summary`, `/analytics/{funnel,activity,discovery,research,queue,gmail,events}`.
  - `reports` (unique `(kind, period_key)`) + `pipelines/reporting.py` — daily/weekly/monthly
    Markdown summaries, idempotent upsert. New stage `daily-report:run` + Celery task
    `workers.run_reporting`. `GET /reports/{kind}`.
  - `GET /analytics/export` — streaming CSV, 8 datasets (`companies`, `contacts`, `jobs`,
    `outreach`, `email_queue`, `email_events`, `notifications`, `activity`).
- **Settings** — `notifications.enabled`, `notifications.routes`, `notifications.default_channels`
  (`["telegram"]`), `notifications.max_attempts` (5), `notifications.retry_base_seconds` (60).
- **Config / env** — `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `DISCORD_WEBHOOK_URL`,
  `NOTIFY_EMAIL_TO` (all optional; an unconfigured channel is skipped at delivery).
- **Frontend** — rebuilt dashboard (`/`) with all spec metrics + inline-SVG bar/line/funnel charts
  (`components/charts.tsx`, no chart library); **Notifications** page (filters, retry, resend,
  test); **Activity** timeline page (full-text search + type filter + cursor paging); CSV export
  buttons; nav entries. `lib/api/{analytics,notifications}.ts`.
- **n8n** — `30-daily-report.json` (06:30 cron → `daily-report:run`, alert on failure).
- **Tests** — `tests/unit/test_event_bus.py`, `tests/integration/test_notifications.py`
  (routing / dedup / disabled / delivery / backoff / retry / resend / test endpoint),
  `tests/integration/test_analytics_dashboard.py` (dashboard shape / funnel / timeline search +
  paging / activity series / report idempotency / CSV export / wiring). 367 backend tests pass.

**Changed**
- `Beat` schedule gains `deliver-notifications` (60 s).
- `docs/openapi.json` regenerated.

### M8 — Reply detection, thread tracking, follow-up automation

**Added**
- **`domains/threads`** (ADR-030) — `threads` + `inbound_messages` (migration `0009`),
  `ThreadService`:
  - `record_outbound` (called by the dispatcher's `mark_sent`) upserts the thread on
    `gmail_thread_id` and arms `next_followup_at = sent_at + followups.gap_days_1`.
  - `ingest_inbound` is idempotent on `gmail_message_id`: classifies (rules-first), and for a
    **genuine** reply marks the thread `replied`, pauses the company's queue, flips the
    originating queue row `sent → replied`, and flags a reply draft. OOO auto-replies are
    recorded, no pause; NDRs feed the bounce handler and close the thread.
  - `classify` (`domains/threads/classify`): `is_auto_reply` (OOO), NDR (`mailer-daemon` /
    `X-Failed-Recipients` / "Delivery Status Notification"), intent ∈ `{positive, question,
    not_now, rejection, referral, other}`. `replies.classifier_llm_enabled` gates an optional
    LLM refinement of ambiguous intents (advisory only).
- **Gmail adapter** gains `get_profile` / `list_history` / `list_message_ids` / `get_message`
  (still `httpx`, no SDK); `FakeGmailClient` gains an `inbox`.
- **`pipelines/reply_scan`** (`reply-scan:run`) — polls Gmail from `gmail_sync_state.history_id`
  (falls back to `messages.list q=replies.poll_query`), resumable, idempotent.
- **`pipelines/followups`** (`followups:run`) — (1) drafts a reply for any `replied` thread that
  lacks one; (2) for each `awaiting_reply` thread whose `next_followup_at` has come and that is
  under `followups.max`, takes the pre-generated `follow_up_{n}` draft (generates it if missing),
  auto-approves + **enqueues it through `EmailQueueService.enqueue`** (threaded into the original
  Gmail thread via `parent_message_id`), advances the timer; (3) closes threads that exhausted
  their follow-ups (`followups.close_grace_days`) — cold row `sent → closed`.
- **`email_queue`** transitions: `sent → replied`, `sent → closed`,
  `<non-terminal> → waiting_cooldown(reply_pause)` (never auto-promoted) `→ scheduled` via
  `POST /threads/{id}/resume-queue`. New events: `bounced`, `replied`, `closed`,
  `queue_paused_by_reply`, `resumed`, `followup_queued`.
- **`generate_reply_draft`** / **`generate_followup`** (`pipelines/outreach_gen`) reusing the M3
  LLM machinery; `reply_draft_v1` prompt + offline echo stub.
- API: `GET /threads` (filters), `GET /threads/{id}` (interleaved outbound + inbound timeline +
  `reply_draft_id`), `PATCH /threads/{id}`, `POST /threads/{id}/draft-reply` |
  `/resume-queue` | `/cancel-queue`; `POST /pipeline/stages/reply-scan:run` | `followups:run`;
  `GET /analytics/outreach` (`sent / delivered / bounced / replies / follow-ups`, reply & bounce
  rates, `by_day`). Celery `workers.run_reply_scan` / `run_followups`;
  `app.cli pipeline run reply-scan | followups`.
- n8n `20-reply-and-followups.json` — 15-min cron → `reply-scan:run` → `followups:run` with poll
  loops + a failure alert.
- Frontend: **Conversations** page (`/conversations`) — thread list (status / sentiment / next
  follow-up), a slide-over timeline (outbound + inbound interleaved), resume / cancel company
  queue, "Draft a reply", and a 30-day analytics card.
- New settings: `followups.close_grace_days`, `replies.poll_query`,
  `replies.classifier_llm_enabled`.

### M7 — Bulk Automation mode + company cooldown

**Added**
- **`plan_slots`** (`domains/email/policy`, pure, ADR-029) — spreads N sends across upcoming
  windows: random `min_gap_seconds..max_gap_seconds` gaps, rolls to the next window on close,
  never exceeds the **warmup-effective** daily cap per calendar day; seeded RNG → deterministic.
- **`resolve_mode`** — `sending.mode_overrides` (`{"company:<id>": …, "priority:dream": …}`) wins
  over `sending.default_mode`; `EmailQueueService.enqueue` now resolves the mode + priority per
  company.
- **Company serialization (ADR-009)** — `enqueue` defers a row to `waiting_cooldown` when the
  company is `queue_paused`, still cooling, **or already has a live queue row**
  (`company_serialize`). `promote_cooldown_rows` promotes **one** row per company and only when
  it has no active send — siblings drain one per cooldown window, nothing dropped (a test asserts
  queue-count conservation).
- **`BounceService`** (`domains/email/bounce`) — a bounce marks the contact `bounced`,
  suppresses the address, cancels its non-terminal rows, and re-checks the rolling bounce rate
  (`sending.bounce_rate_window_hours` / `bounce_rate_min_sample` / `bounce_rate_pause_threshold`)
  → over threshold trips `sending.global_paused` + a `sending_auto_paused` log. The dispatcher
  calls it on a permanent send failure that `looks_like_bounce`.
- API: `POST /email-queue:bulk-enqueue` (`{company_ids?, dry_run?}` — `dry_run` returns the
  projected timeline for the UI preview), `POST /email-queue/reorder` (`{ordered_ids}` → ascending
  priorities).
- Frontend: **Bulk Automation** card on `/queue` — preview the projected schedule, then enqueue
  every approved draft.
- New settings: `sending.mode_overrides`, `sending.bounce_rate_window_hours`,
  `sending.bounce_rate_min_sample` (migration `0009` seed only, no schema change).

**Notes**
- Bulk and Manual share the M6 dispatcher — one code path for caps / window / suppression /
  idempotency. `send-now` still bypasses window/caps/cooldown but not global pause or suppression.
- Reply ingestion is **polling**; Gmail `users.watch` + Pub/Sub is deferred behind the same port.

### M6 — Email queue + Gmail sending (Manual Approval mode)

**Added**
- **`integrations/gmail`** (ADR-028) — `GmailClient` port + `GoogleGmailClient` over `httpx`
  (OAuth2 token exchange/refresh, `messages.send` with a base64url RFC-822 MIME + resume
  attachment, `userinfo` for the account address); no Google SDK. `FakeGmailClient` for CI.
- **`core/crypto`** — Fernet encrypt/decrypt for secrets at rest (`TOKEN_ENCRYPTION_KEY`);
  `oauth_tokens` rows are ciphertext.
- **`domains/email`** — the full delivery subsystem:
  - `OAuthTokenService` — consent URL, `handle_callback` (exchange + encrypt + store,
    sending-domain check), `get_valid_access_token` (refresh when < 10 min to expiry),
    connect/disconnect/status.
  - `SendingPolicy` — a **pure** decision function: global pause, daily/hourly caps, warmup
    ramp, sending window in the profile timezone → send / defer(reason, retry_at).
  - `EmailQueueService` — the `email_queue` state machine (ADR-019): `enqueue`, `approve`,
    `send_now`, `cancel` (+ syncs the outreach message), `reschedule`, `retry`, and the
    dispatcher-only transitions `mark_sending / mark_sent / mark_failed / defer_to_cooldown /
    cancel_suppressed / promote_cooldown_rows`. Every transition writes an `email_events` row.
  - `dispatcher.run_dispatch` — the Beat send loop: global pause → caps/window → promote
    cleared cooldowns → per row under `SELECT … FOR UPDATE SKIP LOCKED`: re-check guards →
    suppression re-check → `scheduled→sending` (**committed before the Gmail call**) → send →
    `sent` (+ bump `companies.cooldown_until`) | transient-fail → backoff retry | exhausted →
    `failed`.
- **Beat schedule** — `drain_email_queue` every 2 min, `refresh_gmail_token` every 30 min
  (ADR-007: Beat owns the safety-critical loop).
- Migration `0008_m6_email_queue`: `email_queue`, `email_events`, `oauth_tokens.email_address`
  (reversible; no drift); idempotently seeds `sending.max_attempts` + `sending.retry_base_seconds`.
- API: `GET /email-queue` (+ `/{id}` with the full `events[]` audit trail + message snapshot),
  `GET /email-queue/status` (`global_paused`, sent-today/hour vs caps, warmup-effective cap,
  window state, `next_send_at`, `gmail_connected`, counts by status), `POST /email-queue:pause`
  | `:resume` (global emergency stop), `POST /email-queue/{id}/approve` | `/send-now` | `/cancel`
  | `/retry`, `PATCH /email-queue/{id}` (reschedule / reprioritise); `GET /gmail/status`,
  `GET /gmail/oauth-url`, `POST /gmail/connect` | `/disconnect`.
- **`POST /outreach/{id}/approve` now enqueues** — marks the message `approved` **and** creates
  the `email_queue` row (`scheduled`, or `waiting_cooldown` if the company is cooling down);
  LinkedIn requests are approved but not enqueued. `POST /outreach/{id}/reject` cancels the queue
  row if one exists.
- n8n `20-sending-monitor.json` — 30-min cron → `GET /email-queue/status` → alert if
  `global_paused` or any `failed` rows (Beat does the sending; n8n only watches).
- Frontend: **Send queue** page (`/queue`) — sending-status panel (caps / window / next send /
  emergency stop), Gmail connect card, tabbed queue (Active / Failed / Sent / Cancelled / All)
  with per-row audit timeline, send-now / retry / cancel; plus the `/settings/gmail/callback`
  OAuth landing page.
- New env config: `TOKEN_ENCRYPTION_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`,
  `GOOGLE_OAUTH_REDIRECT_URI`, `GMAIL_SENDING_DOMAIN`.

**Notes**
- Manual Approval is the only send mode here; bulk spread, warmup enforcement beyond the cap
  ramp, bounce auto-pause, and reply-aware queue pausing are M7/M8.
- `send-now` bypasses window / caps / cooldown but **not** the global pause or suppression.
- `email_queue.status` / `email_events.type` are `text` + CHECK (the vocab still gains
  reply/follow-up states in M7/M8).

### M5 — Personalized outreach + resume matching + scoring

**Added**
- **`domains/outreach`** — `resumes` + `outreach_messages` (content only; delivery is M6):
  models, repository, `OutreachService` (transaction boundary for `save_generation` +
  the manual lifecycle). One active (`draft`/`approved`) message per
  `(company, contact, type)`; a regeneration supersedes the prior (history kept in
  `generations` + `score_breakdown`).
- **`domains/outreach/matcher.py`** — deterministic resume matcher (ADR-027, no AI):
  company `ai_domains` + research stack + matched job title → `resumes.key`; falls back to
  the `is_default` resume.
- **Prompts** (`integrations/llm/prompts/`): `outreach_cold_v1`, `outreach_linkedin_v1`,
  `outreach_followup_v1` (parametrised by follow-up number), `personalization_score_v1`
  (LLM-as-judge, fixed 8-check rubric). `EchoLLMProvider` extended so the whole stage runs
  offline/CI.
- **`pipelines/outreach_gen.py`** — for each `ready` company with a verified engineering
  decision-maker: assemble grounding (research sections + profile + projects + contact
  role) → generate cold email / LinkedIn request / 2 follow-ups → score each → regenerate
  **once** if `< ai.personalization_threshold` (failed checks fed back, keep the higher
  score, flag `needs_review`) → attach the matched resume → persist. Reuses the M3
  `LLMRouter` + `llm_calls` cache + cost ledger + monthly budget guard (halts the batch on
  `AiBudgetExceeded`). `regenerate_message()` powers the single-draft regenerate.
- **`integrations/storage`** — `ResumeStorage` port + `LocalResumeStorage` (dir configured
  by `RESUME_STORAGE_DIR`); a Supabase Storage bucket drops in behind the same interface.
- Migration `0007_m5_outreach`: `resumes`, `outreach_messages` (+ CHECK vocab, partial
  unique "one active per target+type", `updated_at` triggers); idempotently seeds the
  `outreach.*` settings and merges the outreach purposes into `ai.model_routing` /
  `ai.model_fallback`.
- API: `GET /outreach` (filter by company/contact/type/status/needs_review/min_score),
  `GET/PATCH /outreach/{id}`, `POST /outreach/{id}/regenerate` (synchronous, supersedes),
  `POST /outreach/{id}/approve` | `/reject`, `GET/POST/DELETE /resumes`,
  `POST /pipeline/stages/outreach-gen:run`. Celery `workers.run_outreach_gen`;
  `app.cli pipeline run outreach-gen [--company … --force]`.
- n8n `10-daily-discovery.json` → after contact discovery, `outreach-gen:run` with its own
  poll loop + failure alert; drafts then wait for manual approval (M6).
- Frontend: company **Outreach** tab (per-type cards — rendered email, score + per-check
  breakdown, edit subject/body, regenerate-with-instructions, approve/reject), a
  **Resumes** manager page (upload / tag / set default / delete), and an **Outreach**
  needs-attention list (low-score drafts, bulk approve/reject).
- New env config: `RESUME_STORAGE_DIR` (default `./var/resumes`).

**Notes**
- `approve`/`reject` here only move message status; the `email_queue` row is created in M6.
- `outreach_messages.type` / `status` are `text` + CHECK (the vocab may still evolve);
  ADR-027.

### M4 — Automated contact discovery + email resolution

**Added**
- **`integrations/contacts`** (people-finding, ADR-026): `ContactSourceProvider` protocol +
  registry, `site_pages` (team/about/leadership pages) and `job_postings` (addresses +
  names in JDs) providers — public data only, provenance on every candidate.
- **`integrations/enrichment`** (work-email resolution, ADR-026): `EmailEnrichmentProvider`
  protocol + registry, `pattern` (first/last @ domain patterns), a fully functional
  `hunter` provider (disabled unless an API key is configured), an `apollo` stub; plus
  `verify.py` — syntax → MX → optional SMTP `RCPT` probe → `deliverable`/`risky`/`invalid`
  + confidence.
- **`domains/contacts` extension** — `ContactService.ingest` (upsert: classify → dedup →
  merge candidates → promote the best **verified-or-public** email → score), plus the
  contact columns `email_candidates`, `provenance`, `discovery_source`, `review_status`,
  `discovery_score` (migration `0006_m4_contacts_enrichment`).
- **Compliance (Q1, `docs/compliance.md`, ADR-012 now Accepted)**: public data only,
  **no guessed email is ever sent** (verified-or-public only), verify-before-send,
  suppression enforced at write + send, opt-out line in every email, EU/UK contacts held
  `review_required` for manual clearance, 12-month retention for un-engaged contacts.
- **`pipelines/contact_discovery.py`** — async fetch (people + enrichment + verification)
  then sync persist via `ContactService.ingest`; promotes a company to `ready` once it has
  an emailable decision-maker; `reverify_contact()` powers single-contact re-verification.
- API: `POST /companies/{id}/contacts:discover`, `POST /contacts/{id}/verify-email`,
  `POST /pipeline/stages/contact-discovery:run`. Celery `workers.run_contact_discovery`;
  `app.cli pipeline run contact-discovery`.
- n8n `10-daily-discovery.json` → after research, `contact-discovery:run` with its own poll
  loop + failure alert.
- Frontend: company **Contacts** tab shows email-status + review badges, ranked email
  candidates with provenance, per-contact "Verify email", and a "Discover contacts" action.
- New settings: `contacts.*` (people/enrichment providers, `email_verification_mode`,
  `min_email_confidence`, `eu_review_required`, `discovery_batch_limit`).

### M3 — AI company research

**Added**
- **`integrations/llm/`** — the LLM layer behind `LLMProvider` (ADR-010 / ADR-025):
  `OpenAICompatProvider` (OpenAI-compatible `/chat/completions` over `httpx`, no SDK),
  `OpenAIProvider` + `OpenRouterProvider`, a deterministic offline `EchoLLMProvider`,
  a per-model `pricing` table (settings-overridable), and `LLMRouter` — task→model routing
  from `settings["ai.model_routing"]` with transient retry + OpenAI↔OpenRouter fallback.
- **Versioned prompt templates** (`integrations/llm/prompts/`): `research_v1.md`,
  `why_company_v1.md`; active version per purpose is settings-overridable
  (`ai.prompt_versions`) and recorded on every artifact + baked into the cache key.
- **`domains/ai`** — `llm_calls` cost ledger + response cache: `AiLedgerService`
  (`lookup_cache`, `record`, `month_to_date_spend`, `check_budget` → `AiBudgetExceeded`,
  `spend_report`). `cache_key = sha256(prompt_version + normalized_context)`, `unique`.
- **`domains/research`** — `company_research` (one current row/company) +
  `company_research_versions` (append-only history); `ResearchService.save` archives the
  previous row, writes the new one, and promotes hot fields (`status → researched`,
  `has_internships`, `ai_domains`) onto `companies`.
- **`pipelines/research_context.py`** — grounding: company site (home/about/careers) visible
  text, tracked job descriptions, discovery `raw_payload`, optional Google News RSS
  (`ai.news_lookup_enabled`); every block source-attributed; best-effort / offline-degradable.
- **`pipelines/research.py`** — select new/stale companies → build context → cache lookup →
  budget check → generate (JSON, one bounded repair retry) → record `llm_calls` → persist +
  version + promote → `researched`. Cache hit re-persists at $0 with no new ledger row;
  malformed-after-repair fails the item with **no** partial row; budget-exceeded halts the batch
  (`partial` + `stats.halted`, `sending_auto_paused`-style log; channel delivery is M9).
- Migration `0005_m3_research`: `llm_calls`, `company_research`, `company_research_versions`
  (reversible); idempotently seeds the new `ai.*` settings and rewrites `ai.model_routing`
  only if untouched since the 0002 seed.
- API: `POST /pipeline/stages/research:run`, `GET /companies/{id}/research` (+ `?history=true`),
  `POST /companies/{id}/research` (`409` when fresh unless `?force=true`, else `202` + scoped
  run), `GET /analytics/ai-spend`. Celery `workers.run_research`;
  `app.cli pipeline run research [--company … --force]`.
- n8n `10-daily-discovery.json` → after discovery, `companies_new > 0` triggers `research:run`
  with its own poll loop + failure alert.
- Frontend: company **Research** tab (6 sections + "Why This Company" + cited sources +
  model/version/cost/confidence badges + Regenerate + history) and a dashboard **AI-spend**
  widget (spend vs budget, by purpose).
- New env config: `OPENAI_API_KEY`, `OPENROUTER_API_KEY`, `OPENAI_BASE_URL`,
  `OPENROUTER_BASE_URL`, `AI_OFFLINE`.
- `docs/prompts.md` — prompt-versioning + cache policy.

**Decisions**
- ADR-025: LLM over raw OpenAI-compatible REST; task routing + fallback; offline echo provider;
  ledger/cache in `domains/ai` to keep the integration boundary clean.
- Open question **Q6** (research news lookup) resolved — free site + RSS grounding for v1.

**Not in scope**: contact discovery (M4), outreach generation / sending / follow-ups.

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
