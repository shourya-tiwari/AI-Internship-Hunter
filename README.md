<div align="center">

# 🎯 AI Internship Hunter

**An autonomous, single-operator pipeline that finds AI/ML internships and does the outreach for you — discover companies, research them with an LLM, find the right engineers, write personalized emails, send on a safe human-like schedule, track every reply, and never miss a follow-up.**

[![CI](https://github.com/shourya-tiwari/AI-Internship-Hunter/actions/workflows/ci.yml/badge.svg)](https://github.com/shourya-tiwari/AI-Internship-Hunter/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/shourya-tiwari/AI-Internship-Hunter?sort=semver)](https://github.com/shourya-tiwari/AI-Internship-Hunter/releases)
![Python](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Celery](https://img.shields.io/badge/Celery-37814A?logo=celery&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js%2015-000000?logo=next.js&logoColor=white)
![Postgres](https://img.shields.io/badge/PostgreSQL%2016-4169E1?logo=postgresql&logoColor=white)
![Tests](https://img.shields.io/badge/tests-398%20passing-brightgreen)
![mypy](https://img.shields.io/badge/mypy-strict-blue)
![License](https://img.shields.io/badge/license-proprietary-lightgrey)

**Status: `v1.0.0` — all 12 milestones (M0–M11) complete.**

[Getting Started](GETTING_STARTED.md) · [Architecture](docs/ARCHITECTURE.md) · [API Spec](docs/API_SPEC.md) · [Decisions (34 ADRs)](docs/DECISIONS.md) · [Roadmap](docs/ROADMAP.md)

</div>

---

## The problem

Finding an internship is a data-pipeline problem wearing a trench coat: search hundreds of company sites, figure out which ones actually do ML, find the one engineer who'll read a cold email, research the company well enough to say something non-generic, write the email, send it at a sensible time, remember to follow up twice, notice when someone replies, and keep all of it straight across weeks.

People do this by hand, badly, in spreadsheets.

**AI Internship Hunter automates everything except the human interaction.** You review opportunities and reply to real humans; the system does the rest, on a schedule, with guardrails.

---

## What it does

```mermaid
flowchart LR
    A[Discover<br/>companies] --> B["Score +<br/>filter"]
    B --> C[Research<br/>with LLM]
    C --> D[Find engineering<br/>decision-makers]
    D --> E["Resolve + verify<br/>work emails"]
    E --> F["Generate personalized<br/>outreach + 2 follow-ups"]
    F --> G{"Review +<br/>approve"}
    G --> H[Send on a randomized<br/>human-like schedule]
    H --> I[Track replies,<br/>classify intent]
    I --> J[Auto-schedule<br/>follow-ups]
    I --> K[Dashboard, reports,<br/>notifications]
    J --> H
```

| Capability | What it means in practice |
|---|---|
| **Autonomous discovery** | 7 source providers (Greenhouse, Lever, Ashby, YC, RSS, careers pages, VC portfolios) behind one interface, fanned out concurrently, deduplicated, and scored by a deterministic rubric. |
| **AI company research** | Each company researched with an LLM (OpenAI / OpenRouter, or a deterministic offline provider) — technical stack, hiring intel, a grounded "why this company" — cached, cost-metered, and budget-capped. |
| **Compliance-first contact discovery** | Public data only, provenance on every field, **no guessed emails are ever sent** (verified-or-nothing), EU/UK contacts held for review. |
| **Personalized outreach** | Cold email + LinkedIn request + two follow-ups per company, each scored by an 8-check LLM judge, regenerated once if it's weak, with the best-matching resume attached. |
| **Safe sending** | A state-machine email queue drained by a dedicated loop that respects a send window, daily/hourly caps, a warmup ramp, per-company cooldown, and a rolling bounce-rate emergency stop. |
| **Bulk automation** | Opt-in bulk mode with a projected-schedule preview, randomized intervals, and one-active-outreach-per-company serialization — cooldown *delays*, never *drops*. |
| **Reply tracking & follow-ups** | Gmail polled for replies, threaded, intent-classified (positive / question / rejection / referral / …); a genuine reply pauses that company's queue and stops its follow-ups. |
| **Smart notifications** | An in-process event bus routes 14 event types to Telegram / Discord / email with configurable per-event routing and exponential-backoff delivery. |
| **Operator dashboard** | Every headline metric as a live `COUNT`, a response funnel, a searchable activity timeline, daily/weekly/monthly reports, and CSV export of 8 datasets. |
| **Production hardening** | Circuit breakers on every external call, a database dead-letter queue, `Idempotency-Key` on every trigger, a data-retention purge with GDPR erasure, Prometheus metrics, and a one-command deploy. |

---

## Screenshots

> 📸 _Screenshots to be captured into `docs/screenshots/` — run the stack (`docker compose --env-file .env -f infra/docker-compose.yml up`) and grab these views._

| View | Route | Shows |
|---|---|---|
| **Operator dashboard** | `/` | Every headline metric as a live count, the response funnel, 30-day activity charts, Gmail/queue/notification status, the latest daily-report card |
| **Send queue & approvals** | `/queue` | Queued / sending / sent rows, the sending-status summary (window, caps, warmup), bulk-enqueue with a projected-schedule dry-run, per-row send-now / cancel / retry |
| **Outreach review** | `/outreach` | Drafted cold emails + follow-ups with personalization scores, inline edit, approve (→ enqueue) |
| **Conversations** | `/conversations` | Threaded outbound + inbound, classified reply intent, set-sentiment, resume/cancel queue |
| **Discovery** | `/discovery` | "Run discovery now", recent pipeline runs with per-stage stats |
| **Operations** | `/ops` | Diagnostics snapshot, circuit-breaker state, the dead-letter queue with requeue/discard |
| **Activity timeline** | `/activity` | Full-text-searchable feed of every domain event, type filter, cursor paging |

---

## Architecture in one screen

```mermaid
flowchart TB
    subgraph Client
        UI[Next.js 15 dashboard<br/>TanStack Query]
    end

    subgraph Orchestration
        N8N["n8n<br/><i>cron + sequencing only<br/>ZERO business logic</i>"]
    end

    subgraph Backend["Modular monolith — one codebase, three entrypoints"]
        API[FastAPI<br/>service layer]
        WORKER[Celery worker<br/>pipeline stages]
        BEAT["Celery Beat<br/><i>safety-critical loops:<br/>send drain, token refresh,<br/>notify delivery, retention</i>"]
    end

    subgraph Domains["domains/ (strict import boundaries)"]
        D1[companies · jobs · contacts]
        D2[research · ai]
        D3[outreach · email · threads]
        D4[notifications · analytics · ops]
    end

    subgraph Adapters["integrations/ (ports and adapters, fakes for CI)"]
        P1[7 source providers]
        P2[LLM providers]
        P3[Gmail]
        P4[enrichment]
        P5[Telegram/Discord/email]
    end

    DB[(PostgreSQL 16<br/>26 tables · pg_trgm · citext)]
    REDIS[(Redis<br/>Celery broker)]

    UI -->|"REST /api/v1<br/>Bearer token"| API
    N8N -->|"POST /pipeline/stages/*:run<br/>+ Idempotency-Key"| API
    API --> Domains
    WORKER --> Domains
    BEAT --> Domains
    Domains --> Adapters
    API --> DB
    WORKER --> DB
    BEAT --> DB
    WORKER <--> REDIS
    BEAT --> REDIS
    P2 -.-> OpenAI[OpenAI / OpenRouter]
    P3 -.-> Gmail[Gmail API]
```

**The service layer is the core.** API routers, the `app.cli`, Celery tasks, and n8n (via HTTP) are all thin entrypoints calling the same services. Every pipeline stage is **idempotent**, **async-start + pollable**, and **runnable from the CLI** — so the whole system is testable without n8n, and n8n can go down without stopping sends.

---

## The pipeline, walked through

| Stage | Trigger | What happens | Idempotency |
|---|---|---|---|
| **discovery** | n8n 09:00 / UI / CLI | Async fan-out over enabled providers → normalize → dedup (`core/dedup`) → deterministic score → persist. Emits `internship_discovered`. | Re-run upserts; ATS id / posting URL are authoritative keys. |
| **research** | chained after discovery | For each new/stale company: build grounding context (site + tracked job descriptions + optional Google News) → LLM → validate JSON → persist versioned artifact → promote hot fields. Cache keyed by `sha256(prompt_version + input)` → $0 on a hit. | `unique(cache_key)`; budget guard pauses the stage. |
| **contact-discovery** | chained / per-company | People providers (site pages, job postings) → email enrichment (pattern / Hunter) → **MX/SMTP verification** → `ContactService.ingest` promotes **only verified** emails, holds EU/UK for review, drops suppressed. Emits `engineering_contact_found`, `work_email_found`. | Upsert enriches; never re-promotes a guessed email. |
| **outreach-gen** | chained / per-company | Per ready company with a verified decision-maker: generate cold email + LinkedIn + 2 follow-ups → 8-check LLM personalization score → regenerate once if `< threshold` → match a resume by `key`. Emits `outreach_generated`. | One active message per (target, type); both generations stored for eval. |
| **approve** | **you** | Reading a draft, editing it, hitting Approve. A cold email → **enqueued**; LinkedIn → approved, not enqueued. | `unique(outreach_message_id)` on the queue row. |
| **dispatch** | Celery Beat, every 2 min | `global pause → caps + window → promote cleared cooldowns → per row: FOR UPDATE SKIP LOCKED → re-check → suppression re-check → scheduled→sending (commit) → Gmail send → sent / retry(backoff) / failed`. Appends an opt-out footer if missing. | `sending` row committed *before* the network call; the lock + unique key make a redelivered task a no-op. |
| **reply-scan** | n8n, every 15 min | Poll Gmail from the stored `history_id` (fallback `messages.list`) → classify → for a genuine reply: thread `replied`, pause the company's queue, flip the originating row `sent→replied`, flag a reply draft. Emits `positive_reply` / `question_reply` / … | Idempotent on `gmail_message_id`; resumable from `history_id`. |
| **followups** | n8n, every 15 min | Draft replies for `replied` threads; enqueue due `follow_up_{n}` (threaded into the original Gmail thread); close threads that exhausted their follow-ups. Emits `followup_due`. | Timer-driven; a reply cancels pending follow-ups. |
| **daily-report** | n8n 06:30 / API | Aggregate the period's `activity_log` + a dashboard snapshot → render Markdown → upsert. | Idempotent on `(kind, period_key)`. |
| **retention** | n8n 03:00 / Beat 03:17 | Bounded per-table purge (floored windows, `dry_run`); 12-month unengaged contacts hard-deleted + suppressed. `suppression_list` is never touched. | Bounded `DELETE`/`UPDATE`; every run a `pipeline_runs` row. |

---

## Deep dives

<details>
<summary><b>AI / LLM architecture</b> — vendor-neutral, offline-testable, cost-controlled</summary>

- **No SDK.** Both OpenAI and OpenRouter are called over their shared `POST /chat/completions` JSON API with `httpx`. `OpenAICompatProvider` is the workhorse; the vendor classes only supply base URL + auth.
- **Task routing with fallback.** `settings["ai.model_routing"]` maps a *purpose* (`research`, `score`, `outreach_cold`, …) to `"<provider>:<model>"`; transient errors retry with backoff then fail over to `settings["ai.model_fallback"]`.
- **Deterministic offline provider.** `EchoLLMProvider` returns schema-valid JSON and is selected automatically when no key is set or `AI_OFFLINE=true` — **CI and keyless local dev run the entire research + outreach pipeline with zero spend and zero network.**
- **Cache + ledger + budget** live in `domains/ai` (not `integrations/llm`, so the import boundary holds). `cache_key = sha256(prompt_version + canonical_json(input))`; a hit costs $0 and writes no ledger row. `settings["ai.monthly_budget_usd"]` (default $20) pauses AI stages when exceeded.
- **Versioned prompts.** Every stored artifact records `model` + `prompt_version`; changing a prompt bumps its version and invalidates the cache. `[ADR-010, ADR-025]`
</details>

<details>
<summary><b>Discovery provider architecture</b> — plugins behind one interface + a registry</summary>

- One `SourceProvider` protocol; seven implementations: `greenhouse`, `lever`, `ashby`, `yc`, `rss`, `careers_page`, `vc_portfolio`.
- Enabled set + per-provider config live in the `settings` table (`providers.enabled`, `providers.config`), editable at runtime via `PATCH /settings` or the Providers UI page.
- A **`PoliteClient`** wraps every fetch: global concurrency limit, per-host rate limiting, retry with `Retry-After`, in-run ETag/Last-Modified conditional GETs, and `robots.txt` for HTML fetches (ATS JSON APIs opt out, `[ADR-024]`).
- **Async fetch, synchronous persist** `[ADR-023]`: providers are concurrent async generators; the persist section is one sync block reusing the M1 repositories. A failing provider degrades the run to `partial`, never sinks it.
- LinkedIn / Wellfound are deferred future plugins, not core.
</details>

<details>
<summary><b>Contact enrichment architecture</b> — verified-or-nothing</summary>

- People providers (`site_pages`, `job_postings`) find names + roles from public pages; enrichment providers (`pattern`, `hunter` behind a key, `apollo` stub) propose emails; `verify.py` does MX and optional SMTP `RCPT` probing.
- Multiple candidates are ranked by confidence and **all kept with provenance**. `ContactService.ingest` promotes an email to `contacts.email` **only if verified or public** and above `contacts.min_email_confidence`; a guessed email is never promoted.
- EU/UK contacts get `review_required` and are held out of automated outreach.
- Every ingestion point runs `core/dedup` (`normalize_domain` via tldextract, `normalize_linkedin_url`, pg_trgm fuzzy) — a hit returns `409` + `existing_id`. `[ADR-026, docs/compliance.md]`
</details>

<details>
<summary><b>Outreach generation pipeline</b></summary>

`generate → LLM-judge (8 checks) → regenerate once if < ai.personalization_threshold (70) → resume match`. Both generations, both scores, and the failed-check list are stored for prompt evaluation. Content (`outreach_messages`: subject / body / resume / score) is a **separate table** from delivery (`email_queue`: to_email / status / scheduled_for / gmail ids) `[ADR-027]`.
</details>

<details>
<summary><b>Email queue — a state machine in application code</b> <code>[ADR-019]</code></summary>

```mermaid
stateDiagram-v2
    [*] --> scheduled: approve (cold email)
    [*] --> waiting_cooldown: sibling / company cooldown
    waiting_cooldown --> scheduled: auto-promote (one per company)
    scheduled --> sending: dispatcher (locked, committed)
    sending --> sent: Gmail 2xx
    sending --> scheduled: transient failure (backoff)
    sending --> failed: permanent failure / max attempts
    scheduled --> cancelled: suppressed recipient
    sent --> replied: genuine reply
    sent --> closed: max follow-ups, no reply
    scheduled --> waiting_cooldown: reply on another thread (reply_pause)
```

Every transition emits a domain event and writes an `email_events` row. **Direct repository status writes are forbidden** — the machine lives in `domains/email/service.py`, not in DB triggers.
</details>

<details>
<summary><b>Bulk automation + company cooldown</b> <code>[ADR-009, ADR-029]</code></summary>

- Manual approval is the default; bulk is opt-in per company/priority via `settings["sending.mode_overrides"]`.
- `plan_slots` is a **pure** scheduler: it spreads a batch across the send window with randomized gaps, respecting the warmup ramp.
- **Company cooldown delays, never drops.** One contact per company per cooldown window; siblings sit in `waiting_cooldown` and auto-promote. Tests assert queue-count conservation across the whole flow.
- `BounceService` suppresses the address, cancels its non-terminal rows, and — if the rolling bounce rate over a window crosses the threshold with a large enough sample — trips the **global emergency stop**.
</details>

<details>
<summary><b>Reply detection + follow-ups</b> <code>[ADR-030]</code></summary>

Polling only for v1 (Pub/Sub is stubbed behind the Gmail port). `classify` is rules-first: OOO auto-reply detection, NDR detection (`mailer-daemon` / `X-Failed-Recipients` → bounce handler), then intent. A genuine reply marks the thread `replied`, sets `waiting_cooldown(reply_pause)` on the company's non-terminal rows (**never auto-promoted** — only `POST /threads/{id}/resume-queue`), flips the originating row `sent→replied`, and generates a reply draft.
</details>

<details>
<summary><b>Event bus + notifications</b> <code>[ADR-031]</code></summary>

`core/events.py` is a tiny in-process `EventBus` — a **leaf module** (deferred since `[ADR-022]` "until its first consumer"). Handlers run **synchronously in the emitter's transaction** and must not raise, so a `notifications` row (and an `activity_log` row) commits atomically with the business change. **Delivery is out of band**: a Beat loop sends over the network with exponential backoff, so a slow webhook never blocks or rolls back a pipeline write. Routing is a per-event → channel matrix in `settings`, with a high-signal fallback set.
</details>

<details>
<summary><b>Analytics & dashboard</b> <code>[ADR-032]</code></summary>

`activity_log` is the event bus's second consumer — one row per event, with a lowercased `search` column and a **pg_trgm GIN index** powering the searchable timeline. `AnalyticsService` is **read-only**: every dashboard number is a live `COUNT` / `date_trunc` over the domain tables, so the dashboard can never drift from the data. Charts are hand-rolled inline SVG (no chart library).
</details>

<details>
<summary><b>Reliability — idempotency, retry, circuit breakers, DLQ</b> <code>[ADR-033]</code></summary>

- **Circuit breakers** (`core/resilience.py`, leaf module) wrap the LLM router, the Gmail dispatcher, and every notification channel — open after N consecutive failures, half-open after a cooldown. `count_as_failure` narrows what trips them (a transient timeout, not a malformed response). State is on `/metrics` and `/ops`.
- **Dead-letter queue**: pipeline-stage Celery tasks `autoretry_for` infra errors (DB / broker) with backoff; on final failure they land in `dead_letter_tasks` with args + traceback. Requeue is gated by a **fixed task-name allow-list**.
- **`Idempotency-Key`** on every `POST /pipeline/stages/*:run` — a repeat replays the stored `202` without re-triggering; the key is written in the same transaction as the `pipeline_runs` row.
- **Beat owns the safety-critical loops** so sending survives n8n downtime.
</details>

<details>
<summary><b>Security & compliance</b> <code>[docs/SECURITY.md, docs/compliance.md]</code></summary>

- Single-tenant. Every route is `require_owner` or `require_owner_or_service`; only `GET /health` is public.
- OAuth tokens are **Fernet-encrypted at rest**; parameterized SQL throughout; `problem+json` errors leak no stack traces; token-bucket rate limiting.
- Contact data: public-only, provenance-tracked, verified-or-nothing emails, suppression enforced at write **and** at send, a **guaranteed opt-out footer** on every email, GDPR export + erasure, a 12-month retention purge.
- **M11 security review of the full branch: no HIGH or MEDIUM findings.**
</details>

<details>
<summary><b>Database overview</b> — 26 tables, 11 migrations</summary>

`companies` / `company_sources` / `contacts` / `jobs` / `suppression_list` · `company_research` (+ versions) · `llm_calls` (cache + ledger) · `outreach_messages` ⟂ `email_queue` / `email_events` · `oauth_tokens` (Fernet) / `gmail_sync_state` · `threads` / `inbound_messages` · `notifications` · `activity_log` (pg_trgm GIN) / `reports` · `dead_letter_tasks` / `idempotency_keys` · `pipeline_runs` / `stage_runs` · `settings` / `profile` / `resumes`. Soft-delete only for `companies` and `contacts` `[ADR-018]`; everything else hard-deletes. Full schema: [`docs/DATABASE.md`](docs/DATABASE.md).
</details>

---

## n8n vs FastAPI vs Celery — who owns what

| Concern | Owner | Why |
|---|---|---|
| Business logic, all of it | **FastAPI service layer** | One place to test, one place to change. |
| Cron, stage sequencing, HTTP retries, workflow-health alerts | **n8n** | Visible, editable schedule; **zero business logic** `[ADR-005]`. Version-controlled JSON in `infra/n8n/`. |
| Draining `email_queue` (window / caps / cooldown / retries), Gmail token refresh, notification delivery, nightly retention | **Celery Beat** | Safety-critical — must keep working even if n8n is down `[ADR-007]`. |
| Long pipeline stages (discovery fan-out, research, outreach-gen) | **Celery worker** | Async-start + pollable; the API returns `202` immediately. |
| Running any stage without n8n | **`app.cli`** | Every stage is a CLI command — the backend is fully operable and testable solo. |

---

## Technology stack

**Backend** — Python 3.12 · FastAPI · SQLAlchemy 2.0 (sync) + Alembic · Pydantic v2 · Celery + Redis · `httpx` · `tenacity` · `structlog` · Typer CLI
**Frontend** — Next.js 15 (App Router) · React 19 · TanStack Query · Tailwind · hand-rolled shadcn-style primitives · Vitest
**Data** — PostgreSQL 16 (`pg_trgm`, `citext`, `pgcrypto`, `unaccent`) · Supabase (Postgres + Auth) in production
**AI** — OpenAI / OpenRouter over OpenAI-compatible REST (no SDK) · deterministic offline provider for CI
**Infra** — Docker Compose (8 services) · n8n · GitHub Actions CI · optional OpenTelemetry
**Quality** — `ruff` (lint + format) · `mypy --strict` · `import-linter` (3 module-boundary contracts) · `pytest` (hermetic — no network, no n8n)

---

## Milestones (M0 → M11, all shipped)

| | Milestone | Highlights |
|---|---|---|
| M0 | Foundations | Modular-monolith skeleton, pluggable auth, CI, Docker Compose |
| M1 | Data core | CRUD + first-class dedup (`core/dedup`), deterministic classification |
| M2 | Discovery | 7 providers + registry, `PoliteClient`, scoring engine, `pipeline_runs` |
| M3 | AI research | `integrations/llm` (no SDK), cache + cost ledger + budget guard, versioned prompts |
| M4 | Contact discovery | Public-only, verified-or-nothing emails, EU/UK review gate, `docs/compliance.md` |
| M5 | Outreach generation | LLM personalization judge, regenerate-once, resume matcher |
| M6 | Gmail send (manual) | Encrypted OAuth, `email_queue` state machine, Beat dispatcher |
| M7 | Bulk automation | Pure scheduler, company serialization, bounce-rate auto-pause |
| M8 | Replies & follow-ups | Threading, intent classification, reply-aware queue pause |
| M9 | Smart notifications | In-process event bus, Telegram/Discord/email, routing matrix |
| M10 | Analytics & dashboard | `activity_log` timeline, live-count dashboard, reports, CSV export |
| M11 | Production hardening | Circuit breakers, DLQ, Idempotency-Key, retention + GDPR, `/metrics`, one-command deploy |

Full history: [`CHANGELOG.md`](CHANGELOG.md) · per-milestone completion criteria: [`docs/ROADMAP.md`](docs/ROADMAP.md).

---

## Quick start

**Requires Docker + Compose v2.** Full guide: **[`GETTING_STARTED.md`](GETTING_STARTED.md)**.

```bash
git clone https://github.com/shourya-tiwari/AI-Internship-Hunter.git
cd AI-Internship-Hunter

./start.ps1     # Windows — creates .env, generates secrets, builds, starts, prints your login token
./start.sh      # Mac / Linux / WSL — same thing
```

That's the whole setup — `start.ps1`/`start.sh` handle `.env` creation and secret
generation for you. To do it by hand instead (or to see exactly what they run):

```bash
cp .env.example .env
# minimum: set DEV_OWNER_TOKEN, SERVICE_TOKEN, OWNER_EMAIL
# to send email later: TOKEN_ENCRYPTION_KEY (Fernet), GOOGLE_CLIENT_ID/SECRET

docker compose --env-file .env -f infra/docker-compose.yml up --build
```

| Service | URL |
|---|---|
| API + Swagger | http://localhost:8000/api/v1/docs |
| Dashboard | http://localhost:3000 |
| n8n | http://localhost:5678 |

Sign in with your `DEV_OWNER_TOKEN`. Migrations run automatically. Then follow the [first-run checklist](GETTING_STARTED.md#10-complete-first-time-checklist).

**Local backend dev:**

```bash
docker compose --env-file .env -f infra/docker-compose.yml up db redis      # Postgres + Redis
cd backend && python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]" && cp .env.example .env
python -m app.cli db upgrade
uvicorn app.main:app --reload
# + celery -A app.workers.celery_app.celery_app worker -l info
# + celery -A app.workers.celery_app.celery_app beat -l info
```

---

## Configuration

- **Environment** (`.env`) — secrets, connection strings, deploy flags. Loaded by `app/core/config.py`. Every variable is documented in [`GETTING_STARTED.md §2`](GETTING_STARTED.md#2-environment-setup).
- **Runtime behaviour** — send caps, send window, enabled providers, model routing, notification routes, retention windows — live in the **`settings` table**, seeded from `app/domains/settings/defaults.py`, changed at runtime via `PATCH /api/v1/settings` (no redeploy).

---

## API overview

REST, versioned at `/api/v1`, `problem+json` errors, `Bearer` auth. Swagger at `/api/v1/docs`; the full schema is exported to [`docs/openapi.json`](docs/openapi.json) in CI.

| Group | Endpoints |
|---|---|
| Data | `/companies*` `/contacts*` `/jobs*` (CRUD + search + filter + sort + paginate + dedup) |
| Pipeline | `/pipeline/stages/{discovery,research,contact-discovery,outreach-gen,reply-scan,followups,daily-report,retention}:run`, `/pipeline/runs*`, `/pipeline/providers*` |
| Research / AI | `/companies/{id}/research`, `/analytics/ai-spend` |
| Outreach / send | `/outreach*` `/resumes*` `/email-queue*` (approve, send-now, cancel, pause/resume, bulk-enqueue, reorder) `/gmail*` |
| Replies | `/threads*` |
| Notifications | `/notifications*` (+ `:test`, `/{id}/retry`, `/{id}/resend`) |
| Analytics | `/dashboard/summary`, `/analytics/{funnel,activity,timeline,discovery,research,queue,gmail,events,export}`, `/reports/{kind}` |
| Ops (M11) | `/admin/dead-letters*`, `/admin/diagnostics`, `/metrics`, `/gdpr/{export,erase}` |
| Health | `/health`, `/health/ready` |

Full spec: [`docs/API_SPEC.md`](docs/API_SPEC.md).

---

## Testing & CI

```bash
cd backend
ruff check . && ruff format --check .
mypy .
lint-imports              # 3 module-boundary contracts
pytest                    # 398 tests, hermetic — no network, no n8n

cd ../frontend
npm run lint && npm run typecheck && npm test && npm run build
```

GitHub Actions runs three required jobs on every PR: **backend** (lint + `mypy --strict` + import-linter + `alembic upgrade head` on a throwaway DB + `pytest` + OpenAPI export), **frontend** (prettier + `tsc` + vitest + `next build`), **images** (all three Dockerfiles build).

---

## Deployment

```bash
./infra/deploy.sh                 # pull → build → migrate (one-shot) → roll → /health gate
./infra/n8n/import-workflows.sh    # idempotent import of every workflow (N8N_URL + N8N_API_KEY)
```

In production the bundled Postgres is dropped and `DATABASE_URL` points at Supabase; everything else is unchanged. Migrations are backwards-compatible within a release and run **before** the new code rolls. See [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md), [`docs/RUNBOOK.md`](docs/RUNBOOK.md) (backup / DR / secret rotation), and [`docs/DELIVERABILITY.md`](docs/DELIVERABILITY.md) (SPF/DKIM/DMARC + warmup).

---

## Example end-to-end workflow

```text
09:00  n8n runs: discovery → research → contact-discovery → outreach-gen
       → 6 companies discovered, 4 researched, 3 with verified engineering contacts,
         3 cold emails + 6 follow-ups drafted, all awaiting approval

09:15  You open /outreach, read 3 drafts, tighten one opening line, approve all 3.
       Each cold email is enqueued as `scheduled` for a random time in your window.

09:00–18:00  Celery Beat drains the queue every 2 min — respecting the 5/hour warmup
             cap, the 7-day per-company cooldown, and appending an opt-out footer.
             3 emails sent, 3 conversation threads opened.

Every 15 min  n8n polls Gmail. Day 3: a reply arrives — classified `positive`.
              That company's follow-ups are cancelled; you get a Telegram ping.

You  open /conversations, read it, set the thread to `interested`
     (→ `interview_scheduled` event → dashboard). You reply from Gmail directly.

06:30 next day  The daily report lands on /reports and (if routed) your inbox.
```

---

## v1.0.0 release status

All 12 milestones complete. 398 backend tests, `mypy --strict`, import-linter, frontend build — all green. Security review: no HIGH/MEDIUM findings. [Release notes](https://github.com/shourya-tiwari/AI-Internship-Hunter/releases/tag/v1.0.0).

### Known limitations (intentionally deferred)

- **Notification routing** has no matrix UI yet — routes are editable via `PATCH /settings`; the Notifications page shows current routing + a test-send.
- **Gmail reply detection is polling-only** — `users.watch` / Pub/Sub is stubbed behind the port.
- **`interview_scheduled`** has no automatic emitter — it fires when you set a thread to `interested`.
- **Circuit-breaker / rate-limit state is per-container** — fine for the single-container deploy.
- **Single recipient per notification channel**; single-tenant, no RLS.
- **SPF/DKIM/DMARC + warmup** are operator setup (checklist in `docs/DELIVERABILITY.md`).

### v2 roadmap

LinkedIn + Wellfound source providers · Gmail Pub/Sub push · notification-routing + general settings UI · subject-line / template A/B testing · a Chrome capture extension · calendar integration for interview scheduling · multi-user / RLS. All additive, behind the existing interfaces — see [`docs/ROADMAP.md`](docs/ROADMAP.md) Phase K.

---

## Development notes

- **Docs move with the code.** A milestone PR checks its `docs/TASKS.md` boxes and updates `ARCHITECTURE.md` / `DATABASE.md` / `API_SPEC.md` to match reality. Non-trivial choices get an ADR in [`docs/DECISIONS.md`](docs/DECISIONS.md) (34 and counting).
- **Build foundations before features** — read/research stages before write/send stages, manual sending before bulk. No milestone leaves `main` broken.
- **Strongest technical bets:** modular monolith over microservices · ports & adapters with a fake for every external system · provider plugins behind a registry · strict `import-linter` boundaries · idempotent, pollable, CLI-runnable pipeline stages · async fetch + sync persist · n8n as orchestration only · Celery Beat for the safety-critical loop · the `email_queue` state machine in code, not triggers · company cooldown that delays and never drops · LLM caching + a hard budget cap · a synchronous in-process event bus with out-of-band delivery.

Backend contributor guide: [`backend/README.md`](backend/README.md).

---

<div align="center">
<sub>Built as a portfolio project. Proprietary license — see the repository for terms.</sub>
</div>
