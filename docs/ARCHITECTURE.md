# ARCHITECTURE.md

System architecture for **AI Internship Hunter**. Source of truth for scope is
[`PROJECT_OVERVIEW.md`](./PROJECT_OVERVIEW.md). Decisions referenced as `[ADR-NNN]` are recorded in
[`DECISIONS.md`](./DECISIONS.md).

---

## 1. Context & constraints

| Constraint | Value | Impact |
|---|---|---|
| Users | **Single user, personal use** `[ADR-001]` | No tenant isolation, no `user_id` on domain tables, single Gmail account, single profile row. |
| Orchestration | **n8n is the primary scheduler/orchestrator** `[ADR-005]` | Backend exposes every pipeline stage as an idempotent endpoint. No business logic in n8n. Backend must also be drivable by a CLI so it is testable without n8n. |
| Business logic | **100% in FastAPI backend** | Scoring, dedup, AI pipelines, DB, integrations, safety limits all live here. n8n only sequences HTTP calls. |
| Discovery | **Provider/plugin architecture** `[ADR-011]` | Each source is a self-contained provider behind one interface. LinkedIn/Wellfound are future plugins, not core. |
| Outreach | Manual Approval (default) + Bulk Automation (opt-in) `[ADR-013]` | Both first-class. Bulk gated by a settings flag + guardrails. |
| Compliance | Cold outreach, personal data of third parties | Audit log, verification-before-send, suppression list, GDPR erasure path. |

---

## 2. High-level architecture

```
                        ┌────────────────────────────────────────────┐
                        │                  n8n                        │
                        │  (cron • sequencing • retries • branching)  │
                        │  daily-discovery · research · outreach-gen  │
                        │  daily-report · weekly-analytics workflows  │
                        └───────────────┬────────────────────────────┘
                                        │  HTTPS (service token)
                                        │  POST /api/v1/pipeline/stages/{stage}:run
                                        ▼
┌───────────────┐   REST/JSON   ┌───────────────────────────────────────────────┐
│  Next.js UI   │◄─────────────►│                FastAPI backend                 │
│ (dashboard,   │   (Supabase   │                                               │
│  review,      │    JWT)       │  api/v1  ──►  service layer  ──►  repositories │
│  approvals)   │               │     ▲              │                    │      │
└───────────────┘               │     │              ▼                    ▼      │
                                │   CLI (app.cli)   integrations/      SQLAlchemy│
                                │                   ├ sources/*  (providers)     │
┌───────────────┐  enqueue      │                   ├ llm/*      (OpenAI/OpenR.) │
│ Celery worker │◄──────────────┤                   ├ email/*    (Gmail API)     │
│  + Beat       │  Redis        │                   ├ enrichment/* (contacts)    │
│ (email drain, │──────────────►│                   └ notify/*   (TG/Discord)    │
│  gmail watch) │               └───────────────────────┬───────────────────────┘
└───────────────┘                                       │
                                                        ▼
                                          ┌───────────────────────────┐
                                          │  Supabase PostgreSQL      │
                                          │  (+ Supabase Auth, Storage│
                                          │   for resume files)       │
                                          └───────────────────────────┘

External: Gmail API + Pub/Sub · OpenAI / OpenRouter · Greenhouse/Lever/Ashby boards ·
          YC · VC portfolio pages · Hunter/Apollo (optional) · Telegram · Discord
```

### Why this shape

- **Modular monolith, not microservices** `[ADR-002]`. One deployable backend with strict internal
  module boundaries. A solo project does not need the operational cost of distributed services;
  boundaries are enforced in code so extraction stays cheap later.
- **Ports & adapters (hexagonal)** `[ADR-003]`. Every external system sits behind an interface in
  `integrations/`. Services depend on the interface, never the vendor SDK. Enables fakes in tests
  and swapping providers.
- **The service layer is the real core.** API routers, the CLI, Celery tasks, and (via HTTP) n8n
  are all thin entrypoints that call the same services. This is what makes n8n replaceable.

---

## 3. Backend structure

```
backend/
  app/
    main.py                 # FastAPI app factory, middleware, exception handlers
    cli.py                  # Typer CLI: `python -m app.cli pipeline run daily-discovery` etc.
    core/
      config.py             # pydantic-settings, env-driven
      db.py                 # engine, session, base
      events.py             # in-process domain-event bus (ADR-031); leaf module
      resilience.py         # retry_async + CircuitBreaker for external calls (ADR-033); leaf
      ratelimit.py          # token-bucket ASGI middleware (M11); leaf
      observability.py      # optional OpenTelemetry wiring (M11); inert unless OTEL_ENABLED
      security.py           # Supabase JWT verify, service-token auth for n8n
      logging.py            # structlog JSON logging + correlation id
      errors.py             # domain exception types → problem+json
      pagination.py
    wiring.py               # registers the event-bus consumers (notifications + activity_log)
    domains/
      companies/            # models, schemas, repository, service, router
      jobs/
      contacts/
      research/             # company_research (+ versions); validate, persist, promote hot fields
      ai/                   # llm_calls: response cache + cost ledger + monthly budget guard
      outreach/             # message generation, resume matching, personalization score
      email/                # queue state machine, dispatcher, safety limits
      replies/              # inbound ingestion, thread tracking, intent classification
      followups/            # follow-up scheduling + stop conditions
      applications/         # lifecycle / pipeline board
      notifications/        # event-bus consumer → routed rows → Beat delivery loop (ADR-031)
      analytics/            # activity_log (searchable timeline) + read-only dashboard + reports (ADR-032)
      ops/                  # dead_letter_tasks, idempotency_keys, metrics/diagnostics, GDPR (ADR-033/034)
      profile/              # candidate profile, resumes, settings/feature flags
    pipelines/
      base.py               # RunTracker: owns pipeline_runs + stage_runs, partial-failure, cancel
      models.py             # PipelineRun / StageRun ORM  (run-tracking data lives here, not a domain)
      repository.py service.py schemas.py   # run queries + provider admin (served by api/v1/pipeline.py)
      discovery.py          # M2: async provider fan-out -> dedup -> score -> persist
      research.py
      outreach_gen.py
      send.py               # (thin) marks due items; actual send is the worker loop
      reply_scan.py
      followups.py
      reporting.py
      retention.py          # M11: bounded per-table purge + 12-month unengaged-contact deletion
    integrations/
      sources/
        base.py             # SourceProvider protocol
        greenhouse.py  lever.py  ashby.py  yc.py  vc_portfolio.py  careers_page.py
        rss.py
        registry.py         # name -> provider, enable/disable via settings
      llm/                  # PURE — no DB (cache + ledger live in domains/ai)
        base.py             # LLMProvider protocol + DTOs + error types
        openai_compat.py openai_provider.py openrouter.py   # OpenAI-compatible REST, no SDK (ADR-025)
        echo_provider.py    # deterministic offline provider (keyless dev / CI)
        pricing.py  router.py   # price table; task routing + transient retry + fallback
        prompts/            # versioned templates (research_v1.md, why_company_v1.md ...)
      email/
        gmail.py            # send, watch, history sync, thread fetch
        base.py
      enrichment/
        base.py  pattern_guess.py  hunter.py  apollo.py   # contact email discovery
      notify/
        base.py  telegram.py  discord.py  email_channel.py
    workers/
      celery_app.py
      beat.py               # ONLY infra-periodic: drain email queue, renew Gmail watch, deliver notifications, retries
      tasks.py
    api/
      v1/
        __init__.py         # router aggregation
        pipeline.py         # stage trigger + run status endpoints (called by n8n)
        webhooks.py         # /webhooks/gmail (Pub/Sub push), /webhooks/n8n callbacks
  migrations/               # Alembic
  tests/
    unit/  integration/  fakes/   # FakeSourceProvider, FakeLLM, FakeGmail...
  pyproject.toml
```

### Module dependency rules (enforced by review + import-linter)

- `domains/*` may depend on `core/*` and their own package. **A domain never imports another
  domain's internals** — cross-domain calls go through the target domain's `service` public API.
- `integrations/*` never import `domains/*`. They expose provider-neutral DTOs.
- `pipelines/*` compose `domains/*` services and `integrations/*`. They contain sequencing, not
  business rules (rules live in the domain services).
- `api/*` and `cli.py` and `workers/*` are entrypoints — no logic beyond request/response mapping.

### Layering inside a domain

```
router.py      HTTP only: parse, authorize, call service, serialize. No logic.
service.py     Use-cases / business rules. Transaction boundary. Emits domain events.
repository.py  Persistence only. Returns domain models. No business rules.
models.py      SQLAlchemy ORM models.
schemas.py     Pydantic request/response + internal DTOs.
events.py      Domain event definitions.
```

---

## 4. The pipeline

Each stage is an idempotent, resumable unit. A stage run is recorded in `pipeline_runs` /
`stage_runs` no matter who triggered it (n8n, UI button, CLI, test).

```mermaid
flowchart TD
    A[n8n cron 09:00] --> B[discovery]
    B --> C{new or stale companies?}
    C -- yes --> D[research]
    C -- no --> R[daily-report]
    D --> E[contact-discovery]
    E --> F[outreach-gen]
    F --> G[(email_queue: drafted)]
    G --> H{mode}
    H -- manual --> I[waiting_approval] --> U[user approves in UI]
    H -- bulk --> J[waiting_cooldown / scheduled]
    U --> J
    J --> K[Celery drain loop\nrespects caps + window + cooldown]
    K --> L[sent]
    L --> M[reply-scan\nGmail history sync]
    M --> N{reply?}
    N -- yes --> O[thread: replied\npause company queue\nnotify]
    N -- no --> P[followups\nstop after reply / max]
    O --> Q[analytics]
    P --> Q
    R --> Q
```

### Stage contract

```python
class StageResult(BaseModel):
    stage: str
    run_id: UUID
    status: Literal["success", "partial", "failed"]
    stats: dict[str, int]          # {"found": 40, "new": 8, "skipped_dupe": 32}
    errors: list[StageError]       # per-item, non-fatal
    next: list[str] = []           # hint for n8n branching, e.g. ["research"]
```

n8n pattern per stage: `POST /pipeline/stages/{stage}:run` → returns `run_id` immediately →
poll `GET /pipeline/runs/{run_id}` until terminal → branch on `stats` / `next`. n8n owns retry
(exponential backoff, max attempts) and alerting on failure via its own nodes.

### Idempotency

- Discovery: providers return stable `external_id`; upserts keyed on `(source_key, external_id)`
  and normalized company domain. Re-running a day imports nothing new.
- Research: skipped if `company_research.generated_at` newer than `companies.updated_at` and
  prompt version unchanged.
- Outreach-gen: one active message per `(company, contact, type)`; regeneration supersedes.
- Send: the queue row is the guard — only `scheduled` + `scheduled_for <= now` rows are picked,
  status flips to `sending` under a row lock before the Gmail call.

---

## 5. Discovery provider architecture `[ADR-011]`

```python
class SourceProvider(Protocol):
    key: str                       # "greenhouse"
    kind: Literal["ats", "aggregator", "portfolio", "careers", "rss"]
    requires_config: list[str]     # e.g. ["boards"] or [] 

    async def discover(self, ctx: DiscoveryContext) -> AsyncIterator[RawCompany | RawJob]:
        ...
```

- **Registry** maps `key -> provider`; enabled set and per-provider config live in `settings`
  (DB), editable from the UI. Adding LinkedIn later = new file + registry entry + config, zero
  changes to `pipelines/discovery.py`.
- Each provider emits **provider-neutral DTOs** (`RawCompany`, `RawJob`, `RawContact`). The
  discovery pipeline normalizes, deduplicates, scores, and persists — providers never touch the DB.
- **Politeness built into the base client**: per-host rate limit, backoff, `robots.txt` check for
  HTML providers, cached ETags, configurable user agent.
- **v1 providers**: `greenhouse`, `lever`, `ashby` (JSON board endpoints), `yc` (public company
  data), `vc_portfolio` (config-driven CSS/JSON extractors per fund), `careers_page` (heuristic +
  per-domain overrides), `rss`. **Future**: `linkedin`, `wellfound` — same interface, behind a
  `provider.experimental` flag.

### Company scoring & filtering

Deterministic rubric in `domains/companies/scoring.py` (not AI, so it is testable and cheap):
signals = AI-domain match, has open internship/early-career role, tech-stack keywords, recency of
hiring, company size band (favor small), funding stage, location/remote fit vs profile
preferences. Produces `discovery_score` (0–100) + `priority` bucket. Weights are configurable.
An optional LLM pass only re-ranks the top N borderline cases.

---

## 6. AI components `[ADR-010]` `[ADR-025]`

| Concern | Design (as built, M3) |
|---|---|
| Provider abstraction | `LLMProvider` interface; adapters talk OpenAI-compatible `/chat/completions` over `httpx` (no SDK). `router.py` picks `<provider>:<model>` per task from `settings["ai.model_routing"]`, retries transient errors, then fails over to `settings["ai.model_fallback"]`. `EchoLLMProvider` (deterministic, offline) is auto-selected when keyless or `AI_OFFLINE`. |
| Prompt management | Version-suffixed templates in `integrations/llm/prompts/` (`research_v1.md`). Active version per purpose is `settings["ai.prompt_versions"]`-overridable, recorded on every `llm_calls` + `company_research` row, and part of the cache key — so a bump invalidates the cache and the old research is kept in `company_research_versions`. |
| Caching + ledger | `domains/ai` owns `llm_calls` (kept out of `integrations/llm` so the import boundary holds). `cache_key = sha256(prompt_version + normalized_context)`, `unique`; a hit costs $0 and writes no new row. Every real call writes tokens + `cost_usd` (from `pricing.py`, `ai.model_prices`-overridable). `AiLedgerService.check_budget()` halts a stage when the current-month spend reaches `ai.monthly_budget_usd`. |
| Structured output | `response_format: json_object` + lenient Pydantic models + one bounded repair retry → status `ok` / `repaired` / `failed`; a `failed` item stores **no** `company_research` row. |
| Grounding | Context builder (`pipelines/research_context.py`): company site text (home/about/careers), tracked job descriptions, discovery `raw_payload`, optional Google News RSS — each block tagged with its source URL; output stores `sources[]` and each "Why This Company" bullet must trace to one. Best-effort / offline-degradable. |
| Personalization score | LLM-as-judge with a fixed 8-check rubric returning `{score, checks[]}` (`personalization_score_v1`). `< ai.personalization_threshold` (default 70) triggers **one** regeneration with the failed checks fed back; the higher-scoring draft wins and is flagged `needs_review` if still low. Both attempts are kept in `outreach_messages.generations`. |
| Outreach generation | `pipelines/outreach_gen.py` (M5, ADR-027) — for each `ready` company with a verified engineering decision-maker: assemble grounding (research sections + "why this company" + contact role + operator profile + projects) → generate `cold_email` / `linkedin_request` / `follow_up_1` / `follow_up_2` (each its own versioned prompt) → score → regenerate-once → attach the resume the deterministic `matcher.py` picks → persist via `OutreachService`. Follow-ups carry `parent_message_id` to the cold email. Same router / cache / ledger / budget as research; `sent` status is M6's to set. |

---

## 5b. Contact discovery `[ADR-026]` `[ADR-012]`

Two **separate** provider registries behind their own protocols (M4):

- `integrations/contacts` — *people-finding*: `site_pages` (team / about / leadership pages),
  `job_postings` (names + addresses in JD text). Public sources only; every candidate carries
  `provenance`.
- `integrations/enrichment` — *work-email resolution*: `pattern` (first/last @ domain), `hunter`
  (fully functional, disabled without an API key), `apollo` (stub). `verify.py` runs syntax → MX
  → optional SMTP `RCPT` and returns a status + confidence.

`pipelines/contact_discovery.py` fetches async (people + enrichment + verification), then persists
synchronously through `ContactService.ingest` (classify → dedup → merge candidates → score).
**Compliance is enforced in the domain service, not the pipeline** (`docs/compliance.md`): only a
**verified or publicly-listed** address is ever promoted to `contacts.email`; a bare pattern guess
stays a candidate. Suppressed domains yield the contact but no email. EU/UK contacts are written
`review_status = review_required` and do not advance the company to `ready` until the operator
clears them.

---

## 7. Email subsystem `[ADR-013]` `[ADR-028]`

### Queue state machine (`email_queue.status`) — M6 as built

```
/outreach/{id}/approve ─ enqueue (manual = pre-approved) ─┐
                                                          ▼
   ┌──────────────────┐  cooldown/cap/window/queue_paused   ┌──────────┐  Gmail 2xx  ┌──────┐
   │ waiting_cooldown │ ◄─────────────────────────────────  │ scheduled│ ──────────► │ sent │
   └──────────────────┘  ─── cleared + capacity ──────────► └──────────┘             └──────┘
                                                              │  lock (FOR UPDATE SKIP LOCKED)
                                                              ▼
                                                          ┌─────────┐  transient fail  → scheduled (backoff)
                                                          │ sending │  attempts ≥ max  → failed ─(retry)─► scheduled
                                                          └─────────┘
   any non-terminal ── cancel ──► cancelled          (waiting_approval → scheduled is reserved for bulk, M7)
```

- **Content vs delivery are separate tables**: `outreach_messages` (subject/body/resume/score) and
  `email_queue` (to_email, status, scheduled_for, attempts, gmail ids). One message ↔ one queue
  row (`unique(outreach_message_id)`).
- **Gmail** (`integrations/gmail`, ADR-028): OAuth2 + `messages.send` over `httpx` (no SDK).
  `oauth_tokens` is Fernet-encrypted (`core/crypto`); a Beat task refreshes the access token
  before expiry. The sending account + `profile.from_email` must be on `GMAIL_SENDING_DOMAIN`
  (Q2).
- **`SendingPolicy`** (`domains/email/policy.py`) is a pure function — global pause, daily/hourly
  caps, warmup ramp, window (profile tz) → `send | defer(reason, retry_at)`. Unit-tested with no
  DB.
- **Dispatcher** (`domains/email/dispatcher.run_dispatch`, Celery Beat every 2 min):
  1. Global pause → stop.
  2. `SendingPolicy` on the current sent-counts (from `email_events`) → caps/window.
  3. Promote `waiting_cooldown` rows whose company cooldown has cleared.
  4. For each due `scheduled` row (`FOR UPDATE SKIP LOCKED`, `force_send` first then priority):
     re-check the guards; company cooldown / `queue_paused` → `waiting_cooldown`; **suppression
     re-check** → `cancelled`; `scheduled → sending` **committed immediately**; Gmail send (with
     the matched resume attached) → `sent` (+ `companies.cooldown_until = now + cooldown_days`,
     ADR-009) | transient error → `scheduled` with exponential backoff | exhausted → `failed`.
  - **Idempotency**: the `unique(outreach_message_id)` + the row lock + the pre-send `sending`
    commit mean a redelivered task never re-sends.
- **`send-now`**: `force_send=true`, `scheduled_for=now` → the dispatcher skips window/caps/
  cooldown for that row but still honours global pause + suppression.
- **Bulk mode** *(M7, ADR-029)*: `POST /email-queue:bulk-enqueue` picks every `approved` email
  draft with no live queue row and enqueues it in `bulk` mode. `plan_slots` (pure) spreads
  `scheduled_for` — random `min_gap_seconds..max_gap_seconds` gaps, rolls to the next window,
  never over the warmup-effective daily cap per day. `dry_run` returns the projected timeline.
  Same Beat dispatcher sends them — no second loop. `resolve_mode` picks bulk/manual per company
  via `sending.mode_overrides`.
- **Company cooldown / serialization** `[ADR-009]`: `enqueue` defers a row to `waiting_cooldown`
  when the company is cooling, `queue_paused`, or **already has a live queue row**
  (`company_serialize`). `promote_cooldown_rows` promotes **one** row per company and only when it
  has no active send — siblings drain one per cooldown window, **nothing dropped**. After a send,
  `companies.cooldown_until = now + per_company_cooldown_days`.
- **Reply-aware sequencing** *(M8, ADR-030)*: a genuine inbound → all that company's non-terminal
  queue rows → `waiting_cooldown(reply_pause)` (a `queue_paused_by_reply` event; M9 delivers the
  notification). `reply_pause` rows are never auto-promoted — only `POST /threads/{id}/resume-queue`.
- **Bounce / complaint** *(M7, `BounceService`)*: a bounce (permanent Gmail send failure that
  `looks_like_bounce`, or an M8 NDR) → contact `email_status = bounced` + suppression + cancel its
  non-terminal rows; rolling bounce-rate (`sending.bounce_rate_*`) over threshold → global pause.
- **Safety limits** (all in `settings`): `daily_cap`, `hourly_cap`, `per_company_cooldown_days`,
  `sending_window`, `min_gap_seconds` / `max_gap_seconds`, `warmup_schedule`, `global_paused`.

### Deliverability guardrails (documented, partly ops)

SPF/DKIM/DMARC on the sending domain; warmup ramp for `daily_cap`; plaintext-first bodies; one
tracking-free link max; unsubscribe/opt-out line; suppression list enforced at enqueue and at send.

---

## 8. Replies & follow-ups  `[ADR-030]` — M8 as built

- **Ingestion = polling** (`pipelines/reply_scan`, `reply-scan:run`, n8n 15-min cron). Reads
  from `gmail_sync_state.history_id` via `users.history.list`, falling back to
  `users.messages.list q=replies.poll_query` the first time. Idempotent on
  `inbound_messages.gmail_message_id`, resumable via the stored history id. Gmail `users.watch` +
  Pub/Sub is a future optimisation behind the same `GmailClient` port (no webhook yet).
- **Threading**: the dispatcher's `mark_sent` calls `ThreadService.record_outbound` → upsert
  `threads` on `gmail_thread_id`, `status = awaiting_reply`,
  `next_followup_at = sent_at + followups.gap_days_1`. Inbound is matched by `gmail_thread_id`.
- **Classification** (`domains/threads/classify`, rules first): `is_auto_reply` (OOO:
  `Auto-Submitted` header, "automatic reply"), NDR (`mailer-daemon` / `X-Failed-Recipients` /
  "Delivery Status Notification" → `BounceService`), then `intent ∈ {positive, question, not_now,
  rejection, referral, other}`. `replies.classifier_llm_enabled` gates an *advisory* LLM pass;
  it never overrides the auto-reply / NDR verdict. OOO never counts as a real reply.
- **Genuine reply** → thread `replied` (`closed_reason=replied`, `next_followup_at=null`),
  originating queue row `sent → replied`, the company's queue paused (§7), a `reply_draft`
  generated for `positive`/`question`/`referral` (manual send only).
- **Follow-ups** (`pipelines/followups`, `followups:run`): threads `awaiting_reply` with
  `next_followup_at ≤ now` and `followups_sent < max` → take the pre-generated `follow_up_{n}`
  draft (`generate_followup` is the fallback), auto-approve, **enqueue via
  `EmailQueueService.enqueue`** with `parent_message_id` (the dispatcher threads it into the
  original Gmail thread). `followups_sent += 1`; `next_followup_at = now + gap_days_2` then `null`.
  A thread with `followups_sent ≥ max` and `last_outbound_at < now - close_grace_days` →
  `closed(max_followups)`, cold row `sent → closed`.
- **Analytics**: `GET /analytics/outreach` (`days`) aggregates `email_events` + `threads` +
  `inbound_messages` → sent / delivered / bounced / replies / follow-ups + rates + `by_day`.

---

## 9. Notifications  — M9 as built `[ADR-031]`

**The event bus** (`app/core/events.py`) — deferred since ADR-022 "until its first consumer"; M9 is
it. A tiny in-process `EventBus`: `subscribe(name|"*", handler)`, `publish(event, session)`. `core`
stays a leaf (stdlib + sqlalchemy only). 14 event constants:
`internship_discovered`, `engineering_contact_found`, `work_email_found`, `outreach_generated`,
`email_sent`, `positive_reply`, `question_reply`, `rejection_reply`, `referral_reply`,
`followup_due`, `queue_paused_by_reply`, `sending_auto_paused`, `interview_scheduled`,
`pipeline_failed`.

- Handlers run **synchronously in the emitter's transaction** and must not raise (the bus catches +
  logs). So a `notifications` row and an `activity_log` row commit atomically with the write that
  produced them.
- Consumers registered once in `app/wiring.py` (FastAPI factory + Celery app): `record_activity`
  (M10) and `NotificationService.record` — both on `"*"`.
- **Routing**: `settings["notifications.routes"]` is a per-event → `[channel]` matrix; an event
  with no explicit route falls back to `notifications.default_channels` iff it is a
  `HIGH_SIGNAL_EVENTS` member. `notifications.enabled = false` mutes all. 6 h `payload["dedup"]`
  window.
- **Delivery is out-of-band** — `record` only writes `pending` rows; a Beat loop
  `deliver_notifications` (60 s) sends each via `integrations/notify/{telegram,discord,email_channel}`
  (raw httpx, no SDK; typed `NotifyTransient/Permanent/Config` errors), moving the row
  `sent` / `retrying` (exp. backoff `base·2^(n-1)`, cap 1 h) / `failed` (at `max_attempts`) /
  `skipped` (channel unconfigured). Mirrors the M6 dispatcher (ADR-019/028); survives n8n downtime
  and a process restart. The email channel receives a caller-built `GmailSendCtx` so
  `integrations/notify` never imports `domains/email`.
- `interview_scheduled` has no automatic emitter — it fires when the operator sets a thread's
  sentiment to `interested` (`PATCH /threads/{id}`). Reply-parsing is a stretch (Q7).
- **Workflow-level** alerts (an n8n workflow failed, a stage returned `failed`) stay in n8n's own
  Telegram/Discord nodes — orchestration health, not a domain event.

## 9b. Analytics, activity timeline & reports  — M10 as built `[ADR-032]`

- **`activity_log`** — the event bus's 2nd consumer (`record_activity` on `"*"`), one row per
  event. A lowercased `search` = `"title summary"` column with a **pg_trgm GIN index** backs
  `GET /analytics/timeline` (ILIKE `%q%`, base64 `[occurred_at, id]` cursor). Avoids a UNION across
  a dozen domain tables.
- **`AnalyticsService`** — read-only; every dashboard number is a `COUNT`/`date_trunc` over the
  live domain tables, so the dashboard and the tables cannot drift. `/dashboard/summary`,
  `/analytics/{funnel,activity,discovery,research,queue,gmail,events}`. Delegates AI spend +
  outreach funnel to the existing M3/M8 services.
- **`reports`** (unique `(kind, period_key)`) + `pipelines/reporting.py` — daily/weekly/monthly
  Markdown, idempotent upsert; new `daily-report:run` stage + Celery task +
  `infra/n8n/30-daily-report.json` cron.
- **CSV export** — `GET /analytics/export?dataset=…` streams via `csv.writer` + a re-used
  `StringIO` (constant memory); 8 datasets.

---

## 9c. Production hardening  — M11 as built `[ADR-033 / ADR-034]`

- **Resilience.** `core/resilience.py` (leaf) — `retry_async` (tenacity) + a process-local
  `CircuitBreaker`. Every external call is now (retry with backoff) + (breaker): the LLM router
  (per provider key), the Gmail dispatcher send, and each notification channel. When a breaker is
  open the call fast-fails with the same typed transient error, so the existing retry/backoff and
  the `pipeline_failed` / `sending_auto_paused` notifications still fire. Breaker state → `/metrics`
  + `/admin/diagnostics`.
- **Dead-letter queue.** Pipeline-stage Celery tasks run on `ResilientTask`: `autoretry_for` a
  fixed set of infra errors (DB / broker connectivity) with exponential backoff; `on_failure`
  writes `dead_letter_tasks` (`RunCancelled` excluded). The operator inspects `/ops`, then
  requeues (re-dispatch via a **fixed task-name allow-list**) or discards — either way the row is
  hard-deleted, so the table only holds unhandled failures. The Beat loops (`drain_email_queue`,
  `deliver_notifications`) self-heal each tick and are not on `ResilientTask`.
- **Idempotency.** `idempotency_keys` + one `_trigger()` helper behind every `POST /stages/*:run`.
  Lookup runs after auth; a hit replays the stored `202`; a miss stores the key in the **same
  transaction** as the `pipeline_runs` row. Scoped `(key, method, path)`.
- **Retention.** `pipelines/retention.py` + `retention:run` — bounded per-table `DELETE`/`UPDATE`,
  windows from `settings.retention.*` **floored in code**, `dry_run`, every run a `pipeline_runs`
  row. n8n `40-retention` (03:00) is primary; `run_retention_beat` (03:17) is the fallback.
  `suppression_list` is never touched. GDPR: `domains/ops/gdpr.py` (`/gdpr/export`, `/gdpr/erase`).
- **Deliverability.** `domains/email/compliance.ensure_opt_out_footer` in the dispatcher guarantees
  an opt-out line on every send; suppression is re-checked at `enqueue` and again pre-send.
- **Observability.** `MetricsService` — hand-rolled Prometheus text + JSON snapshot (no
  `prometheus_client`). `/health/ready` gains gmail + worker-heartbeat checks. Optional OTel
  (`core/observability.py`, `[otel]` extra) auto-instruments FastAPI / httpx / SQLAlchemy / Celery;
  inert unless `OTEL_ENABLED`.
- **Rate limiting.** `core/ratelimit.py` — token-bucket ASGI middleware, `/health` exempt.
- **Deploy.** `infra/deploy.sh` (build → migrate one-shot → roll → health gate),
  `infra/n8n/import-workflows.sh`, `infra/loadtest/`. See `docs/DEPLOYMENT.md` / `docs/RUNBOOK.md`.

---

## 10. Scheduling responsibilities

| Cadence | Owner | Job |
|---|---|---|
| Daily 09:00 | **n8n** | discovery → (research → contact-discovery → outreach-gen) → daily-report |
| Every 15 min | **n8n** | `20-reply-and-followups` — `reply-scan:run` → `followups:run` (polling; M8) |
| Sunday | **n8n** | weekly-analytics |
| Every 2 min | **Celery Beat** | `drain_email_queue` — send due rows, respect caps/window/cooldown, promote cleared cooldowns, backoff retries (M6) |
| Every 30 min | **Celery Beat** | `refresh_gmail_token` — refresh the access token ahead of expiry (M6); M8 adds Gmail watch renewal here |
| Every 1 min | **Celery Beat** | `deliver_notifications` — send `pending`/`retrying` notification rows with exponential backoff (M9) |
| Daily 06:30 | **n8n** | `30-daily-report` — `daily-report:run` → poll → alert on failure (M10) |
| Daily 03:00 | **n8n** | `40-retention` — `retention:run` (daily Idempotency-Key) → poll → alert (M11) |
| Daily 03:17 | **Celery Beat** | `run_retention_beat` — retention purge fallback if n8n is down (M11) |
| Every 30 min | **n8n** | `20-sending-monitor` — alert if `global_paused` or any `failed` rows (Beat does the work; n8n only watches) |
| On demand | UI / CLI | any stage, via the same endpoints n8n uses |

Rationale: business cadence is visible and editable in n8n; the tight send-dispatch loop and
infra upkeep must keep working even if n8n is down, so they live in Beat `[ADR-005]`.

---

## 11. Communication flow (request lifecycle examples)

**Nightly discovery (n8n-driven)**
```
n8n cron → POST /api/v1/pipeline/stages/discovery:run  (Authorization: service token)
        → backend creates pipeline_run, enqueues Celery fan-out over enabled providers
        → returns {run_id, status: "running"}
n8n polls GET /api/v1/pipeline/runs/{run_id} → {status: "success", stats:{new: 8}, next:["research"]}
n8n branch: stats.new > 0 → POST /pipeline/stages/research:run ... etc.
n8n final → POST /pipeline/stages/daily-report:run → backend sends Telegram/Discord summary
```

**Manual approval (UI-driven)**
```
User opens Review queue → GET /api/v1/email-queue?status=waiting_approval
Edits body → PATCH /api/v1/outreach/{id}
Approves → POST /api/v1/email-queue/{id}/approve
        → service: status → scheduled, scheduled_for computed (window + cooldown)
Celery drain loop later picks it up → Gmail send → email_events + status sent
```

**Inbound reply**
```
Gmail → Pub/Sub → POST /api/v1/webhooks/gmail → enqueue sync_gmail_history
Celery: history.list → new message on known thread → upsert thread + inbound_message
      → classify intent → positive → thread.replied
      → move company's non-terminal queue rows → waiting_cooldown (reply_pause)
      → emit PositiveReply → Telegram notification with "resume / cancel queue" actions
      → generate reply_draft
```

---

## 12. Cross-cutting concerns

- **Config**: `pydantic-settings`, 12-factor env vars; secrets via env / Supabase; no secrets in
  repo. Runtime-tunable knobs (caps, weights, enabled providers, prompt versions) live in the
  `settings` table and are hot-reloaded per request.
- **Auth**: Supabase Auth for the single user's UI session (JWT verified by backend). n8n → backend
  uses a static **service token** with a restricted scope (pipeline + webhooks only). Gmail Pub/Sub
  webhook verified by shared secret + Google JWT.
- **Observability**: structlog JSON logs with a `correlation_id` propagated from n8n through
  services and Celery tasks; `/health` (liveness) and `/health/ready` (DB + Redis + Gmail token);
  `pipeline_runs`/`stage_runs` are the functional audit trail; optional OpenTelemetry export.
- **Error handling**: typed domain exceptions → `problem+json`; external calls wrapped with
  timeout + retry (tenacity) + circuit breaker; non-fatal per-item errors collected in
  `StageResult.errors`, fatal ones fail the stage for n8n to retry.
- **Idempotency keys**: `Idempotency-Key` header honored on `POST /outreach/generate` and
  `/email-queue/{id}/send-now`.
- **Data protection**: `suppression_list`; `DELETE /contacts/{id}` performs hard erasure +
  tombstone; configurable retention job purges stale un-engaged contacts; `raw_payload` jsonb
  retention capped.
- **Testing**: fakes for every integration; provider contract tests against recorded fixtures
  (VCR-style); the pipeline is exercised end-to-end via the CLI with all integrations faked, so CI
  needs no n8n and no network.

---

## 13. Deployment

```
infra/docker-compose.yml:
  api       (FastAPI / uvicorn)
  worker    (Celery)
  beat      (Celery Beat)
  redis
  web       (Next.js, standalone build)
  n8n       (orchestrator; own volume for workflows + credentials)
  db        (postgres:16) ....... local / self-hosted only  [ADR-021]
  migrate   (one-shot: `app.cli db upgrade`, then exits) ... local / self-hosted only
```

Production: the `db` and `migrate` services are omitted; `DATABASE_URL` points at Supabase and
Alembic runs as a release step. Everything else deploys unchanged.

Environments: local (compose, all integrations fakeable), staging, prod (Railway or a VPS).
n8n workflows are version-controlled as exported JSON in `infra/n8n/` and imported on deploy.

---

## 14. Known risks / open questions

Tracked in `DECISIONS.md` §Open Questions. Highlights:

1. **Contact email discovery legality** — pattern-guessing + third-party enrichment carries
   GDPR/CAN-SPAM exposure. Mitigation: verify-before-send, suppression list, opt-out line, EU
   contact handling flag. Needs a firm policy decision.
2. **Gmail account risk** — even guarded bulk sending can get a personal Gmail flagged. Consider a
   dedicated Workspace domain for outreach.
3. **VC portfolio scrapers are brittle** — per-fund HTML changes. Mitigation: config-driven
   extractors + contract tests + graceful per-provider failure.
4. **n8n as scheduler is a single point of failure for discovery** — acceptable (discovery can
   catch up next run); sending does not depend on it.
5. **Personalization score is subjective** — needs a small labelled eval set to tune the rubric.
