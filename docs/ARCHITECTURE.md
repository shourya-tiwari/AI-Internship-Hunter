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
      security.py           # Supabase JWT verify, service-token auth for n8n
      logging.py            # structlog JSON logging + correlation id
      errors.py             # domain exception types → problem+json
      pagination.py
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
      notifications/        # domain events → channels
      analytics/            # dashboard aggregates, daily & weekly reports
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
      beat.py               # ONLY infra-periodic: drain email queue, renew Gmail watch, retries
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
- **Bulk mode scheduling** *(M7)*: on enqueue, spread `scheduled_for` across the next window(s)
  with
  randomized gaps (min/max configurable), respecting per-company cooldown so only one contact per
  company is scheduled per cooldown period; the rest sit in `waiting_cooldown`.
- **Company cooldown** `[ADR-009]`: `companies.cooldown_until`. Emails are **never dropped** for
  cooldown — only re-queued. After a send, `cooldown_until = now + cooldown_days`.
- **Reply-aware sequencing**: any inbound message on a company thread → all that company's
  non-terminal queue rows move to `waiting_cooldown` with `cooldown_reason = "reply_pause"` and a
  notification asks the user to *resume* or *cancel* the remaining queue.
- **Bounce / spam auto-pause**: bounce webhook or Gmail delivery error → mark contact
  `email_status = bounced`, add to suppression list, and if bounce-rate over a rolling window
  exceeds threshold, set global `paused = true` and notify.
- **Safety limits** (all in `settings`): `daily_cap`, `hourly_cap`, `per_company_cooldown_days`,
  `sending_window`, `min_gap_seconds` / `max_gap_seconds`, `warmup_schedule`, `global_paused`.

### Deliverability guardrails (documented, partly ops)

SPF/DKIM/DMARC on the sending domain; warmup ramp for `daily_cap`; plaintext-first bodies; one
tracking-free link max; unsubscribe/opt-out line; suppression list enforced at enqueue and at send.

---

## 8. Replies & follow-ups

- **Ingestion**: Gmail `users.watch` → Pub/Sub → `POST /webhooks/gmail` → enqueue
  `sync_gmail_history` (Celery). Falls back to polling `history.list` every N min if Pub/Sub is
  unavailable. Watch is renewed by Beat (expires ~7 days).
- **Threading**: match inbound `threadId` to `email_queue.gmail_thread_id` → resolve company +
  contact → upsert `threads` + `inbound_messages`.
- **Classification**: cheap LLM (or rules first) → `intent ∈ {positive, interested, question,
  not_now, rejection, auto_reply, referral, other}` + `is_auto_reply`. Out-of-office never counts
  as a real reply (no queue pause, follow-up timer unaffected).
- **Follow-up automation**: `followups` stage schedules `follow_up_1` / `follow_up_2` at
  configurable intervals **only if** no genuine inbound reply and `followups_sent < max`. A real
  reply sets thread `replied` and stops the sequence. Generated follow-ups re-enter `email_queue`.
- **Reply draft**: on `positive`/`question`, generate a contextual draft (loads prior thread +
  research + contact history) into `outreach_messages` as type `reply_draft`, status `draft`,
  surfaced for manual send only.

---

## 9. Notifications

- Domain services emit events (`InternshipDiscovered`, `WorkEmailFound`, `PositiveReply`,
  `FollowupDue`, `InterviewScheduled`, `QueuePausedByReply`, `SendingAutoPaused`).
- `notifications` domain renders per-channel templates and dispatches via `notify/*` adapters
  (Telegram, Discord, email). Each event type × channel is toggleable in settings; failures retry
  with backoff and are recorded.
- **Workflow-level** alerts (a n8n workflow failed, a stage returned `failed`) are handled by n8n's
  own Telegram/Discord nodes — that is orchestration health, not a domain event.

---

## 10. Scheduling responsibilities

| Cadence | Owner | Job |
|---|---|---|
| Daily 09:00 | **n8n** | discovery → (research → contact-discovery → outreach-gen) → daily-report |
| Every ~15 min | **n8n** | reply-scan (if Pub/Sub disabled), followups sweep |
| Sunday | **n8n** | weekly-analytics |
| Every 2 min | **Celery Beat** | `drain_email_queue` — send due rows, respect caps/window/cooldown, promote cleared cooldowns, backoff retries (M6) |
| Every 30 min | **Celery Beat** | `refresh_gmail_token` — refresh the access token ahead of expiry (M6); M8 adds Gmail watch renewal here |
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
