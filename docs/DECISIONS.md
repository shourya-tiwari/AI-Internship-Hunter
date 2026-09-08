# DECISIONS.md

Architecture Decision Record (ADR) for **AI Internship Hunter**.

Each entry: **Context → Decision → Rationale → Alternatives considered → Consequences**.
Status: `Proposed` · `Accepted` · `Superseded by ADR-NNN` · `Deprecated`.
This log is append-mostly: supersede, don't rewrite history.

Format for new entries: copy the template at the bottom.

---

## ADR-001 — Single-user system, no multi-tenancy

**Status:** Accepted (user-confirmed: "one user only … made for personal use")

**Context.** The spec says "the user" throughout. The operator wants a personal tool for their own
internship search.

**Decision.** Build a strictly single-user system. No `user_id`/`org_id` on domain tables, no
row-level security, one `profile` singleton row, one Gmail connection, one set of `settings`.

**Rationale.** Removes auth complexity, tenant isolation, per-user quotas, and a large test
surface. Faster to build and reason about.

**Alternatives.**
- *Multi-tenant from day one* — rejected: large upfront cost for a need that may never exist.
- *Single-user but carry `user_id` everywhere "just in case"* — rejected: dead columns, false
  sense of readiness; a real migration is cleaner.

**Consequences.** A future multi-user pivot is a dedicated migration (add `user_id` + backfill +
RLS + per-user integration credentials). Documented in ROADMAP Phase K. Auth is just "is this the
owner".

---

## ADR-002 — Modular monolith, not microservices

**Status:** Accepted

**Context.** The system has ~10 distinct concerns (discovery, research, contacts, outreach, email,
replies, follow-ups, notifications, analytics, profile) and one developer.

**Decision.** One deployable backend (plus worker/beat processes from the same image). Enforce
module boundaries in code (`import-linter`), not network boundaries.

**Rationale.** Distributed systems add deployment, versioning, tracing, and data-consistency cost
that a solo project cannot absorb. In-code boundaries keep future extraction cheap.

**Alternatives.** Microservices (rejected: operational overkill); single unstructured app
(rejected: becomes unmaintainable, blocks the "modular / SOLID / loosely coupled" requirement).

**Consequences.** Discipline required: no cross-domain internal imports; domains talk via public
service APIs and domain events. If one concern ever needs independent scaling it can be extracted.

---

## ADR-003 — Hexagonal architecture (ports & adapters) for all external systems

**Status:** Accepted

**Context.** The system integrates with many volatile third parties (job boards, VC pages, LLM
vendors, Gmail, enrichment APIs, chat platforms) that must be swappable and testable offline.

**Decision.** Every external system sits behind an interface in `integrations/`. Domain/pipeline
code depends only on the interface. Each integration exposes provider-neutral DTOs. Fakes exist
for every integration and are used in CI.

**Rationale.** Enables offline tests, provider swaps (OpenAI↔OpenRouter), and adding sources
without touching core logic — directly serves the extensibility requirement.

**Alternatives.** Call vendor SDKs directly from services (rejected: untestable, vendor lock-in,
churn ripples through the codebase).

**Consequences.** Slight indirection overhead and DTO mapping boilerplate. Worth it.

---

## ADR-004 — Python 3.12 · FastAPI · SQLAlchemy 2.0 · Alembic · Pydantic v2

**Status:** Accepted (stack from spec)

**Context.** Spec names FastAPI backend + Supabase Postgres.

**Decision.** FastAPI + Uvicorn, SQLAlchemy 2.0 (typed ORM) + Alembic migrations, Pydantic v2 /
pydantic-settings, `httpx`, `tenacity`, `structlog`, `typer` for the CLI.

**Rationale.** Mature, typed, async-capable, matches the spec and the AI ecosystem (Python-first
LLM tooling).

**Alternatives.** Django (heavier, ORM less suited to async pipelines); Node/Nest (spec says
FastAPI; worse LLM tooling). SQLModel (rejected: less mature than raw SQLAlchemy 2.0 for complex
queries/partial indexes).

**Consequences.** Two model layers (ORM + Pydantic schemas) — accepted for clear boundaries.

---

## ADR-005 — n8n is the primary orchestrator; FastAPI owns all business logic

**Status:** Accepted (user-confirmed)

**Context.** The stack lists both n8n and FastAPI. The operator wants automation workflows to be
transparent and editable, but the backend to remain the single, testable source of truth.

**Decision.** n8n owns **only** orchestration: cron scheduling, stage sequencing, HTTP retries,
conditional branching, and workflow-health alerts. It calls FastAPI stage endpoints and polls run
status. **No business logic, data processing, scoring, or DB access in n8n.** Every pipeline stage
is also runnable via `app.cli` so the backend is fully testable without n8n. n8n workflows are
version-controlled as JSON exports in `infra/n8n/`.

The tight email-dispatch loop and infra upkeep (Gmail watch renewal, transient retries) run in
**Celery Beat**, not n8n, so sending keeps working if n8n is down.

**Rationale.** Keeps the backend reusable and portable (another orchestrator could replace n8n
with zero backend changes). Makes schedules and branching visible/editable without redeploying.
Isolates the safety-critical send loop from the orchestration SPOF.

**Alternatives.**
- *n8n runs everything including logic* — rejected by the operator: untestable, logic split across
  two systems.
- *No n8n, pure Celery Beat / APScheduler* — rejected: loses the visual, editable workflow benefit
  the operator wants.
- *Temporal / Prefect / Dagster* — heavier; revisit only if n8n's branching/retry proves
  insufficient.

**Consequences.** Some scheduling lives in two places (n8n for business cadence, Beat for
infra/send). Documented in ARCHITECTURE §10 to avoid confusion. Stage endpoints must be
async-start + pollable and strictly idempotent.

---

## ADR-006 — Supabase Postgres + Supabase Auth + Supabase Storage

**Status:** Accepted (stack from spec)

**Context.** Spec names Supabase (PostgreSQL). Need auth for one user and blob storage for
resumes.

**Decision.** Use Supabase managed Postgres as the database, Supabase Auth for the owner's UI
session (backend verifies JWT via JWKS), Supabase Storage for resume files.

**Rationale.** One managed provider; free tier fits a personal project; PITR backups; avoids
hand-rolling auth.

**Alternatives.** Self-hosted Postgres (more ops); Auth0/Clerk (extra vendor for one user);
S3/R2 for files (extra vendor). NextAuth with a credentials provider (viable fallback if Supabase
Auth friction is high).

**Consequences.** Vendor coupling at the auth/storage edge — both are behind thin wrappers so a
swap is contained. RLS is available if ADR-001 is ever reversed.

---

## ADR-007 — Celery + Redis for background work and infra scheduling

**Status:** Accepted

**Context.** Need async fan-out (discovery, research), a periodic send-dispatch loop, Gmail sync,
and ret/backoff — independent of n8n.

**Decision.** Celery workers + Redis broker + Celery Beat. Beat handles only infra-periodic tasks
(drain email queue, renew Gmail watch, retry transients, recompute cooldowns).

**Rationale.** Mature, well-understood, good tooling (Flower), integrates with the FastAPI image.
Redis is also useful for rate-limit counters, locks, and idempotency-key storage.

**Alternatives.**
- *ARQ* — simpler, async-native; less ecosystem/monitoring. Reasonable if Celery feels heavy.
- *APScheduler in-process* — no separate broker, but no durable retries or horizontal scale.
- *Rely on n8n for all periodic work* — rejected (ADR-005): send loop must survive n8n downtime.

**Consequences.** Extra containers (worker, beat, redis). Task code must be idempotent and safe to
retry.

---

## ADR-008 — Discovery sources as independent providers behind one interface

**Status:** Accepted (user-confirmed)

**Context.** Many heterogeneous sources; some (LinkedIn, Wellfound) are non-compliant / anti-bot
hostile. The operator wants reliability, compliance, and extensibility over coupling.

**Decision.** `SourceProvider` protocol + registry. v1 providers: `greenhouse`, `lever`, `ashby`,
`yc`, `vc_portfolio`, `careers_page`, `rss`. Providers emit neutral DTOs and never touch the DB.
Enabled set + config in the `settings` table (UI-editable). `linkedin` / `wellfound` are future
providers behind a `provider.experimental` flag, added without core changes.

**Rationale.** Compliance-first, maintainable, and open to extension. The pipeline logic
(normalize/dedup/score/persist) is written once and shared.

**Alternatives.** Hard-code each source into the discovery pipeline (rejected: every new source is
surgery); start with LinkedIn/Wellfound scraping (rejected: ToS violation, brittle, account-ban
risk).

**Consequences.** VC-portfolio and careers-page providers need per-site config + contract tests
and will occasionally break; failures are isolated per provider.

---

## ADR-009 — Company cooldown delays, never drops

**Status:** Accepted (from spec, reinforced by user)

**Context.** To avoid spamming a company, only one contact per company is emailed per cooldown
window (default 7 days). The spec is explicit: emails are never discarded for cooldown.

**Decision.** `companies.cooldown_until` gates the dispatcher. Siblings sit in
`email_queue.status = waiting_cooldown` and auto-promote to `scheduled` when the window clears.
A queue-count-conservation invariant is asserted in tests.

**Rationale.** Matches the spec's guiding principle ("never spam") without losing pipeline
coverage.

**Alternatives.** Drop-and-regenerate later (rejected: loses context, wastes AI spend, violates
spec); email everyone immediately (rejected: spam, deliverability harm).

**Consequences.** The queue can hold many deferred rows; UI must make cooldown state visible.

---

## ADR-010 — LLM abstraction with prompt versioning, response caching, cost ledger

**Status:** Accepted

**Context.** Research runs per company and is the main cost driver; prompts will evolve; output
must be structured and trustworthy.

**Decision.** `LLMProvider` interface + task-based model routing (OpenAI ↔ OpenRouter, fallback).
Versioned prompt templates; every stored AI artifact records `model` + `prompt_version`. Response
cache keyed on `sha256(prompt_version + normalized_input)` in `llm_calls`, which also records
tokens + `cost_usd`. Monthly budget cap in `settings` pauses AI stages.

**Rationale.** Controls spend (no re-billing unchanged research), enables safe prompt iteration
and rollback, and gives cost visibility.

**Alternatives.** Direct SDK calls, no cache (rejected: cost + lock-in); a framework like
LangChain (rejected for v1: heavy abstraction, we need only a thin interface).

**Consequences.** Prompt changes must bump a version string (enforced in review). Cache
invalidation is version-driven.

---

## ADR-011 — Start with structured/official discovery sources; defer LinkedIn/Wellfound

**Status:** Accepted (user-confirmed)

**Context.** See ADR-008. This ADR records the *scope/sequencing* decision specifically.

**Decision.** M2 implements only compliant, structured sources (ATS JSON boards, YC, RSS,
config-driven VC portfolios, careers pages). LinkedIn/Wellfound are explicitly out of v1 and only
added later if a compliant API/integration exists.

**Rationale.** Reliability and legal safety of the core pipeline outweigh source coverage.

**Alternatives.** Best-effort LinkedIn scraping in v1 (rejected: ToS, maintenance, ban risk).

**Consequences.** Lower company volume initially; acceptable. Coverage grows as providers are
added.

---

## ADR-012 — Contact email via pattern-inference + optional paid enrichment, verify before send

**Status:** Proposed (needs operator sign-off on compliance policy — see Open Questions)

**Context.** Outreach needs a contactable email. Options: guess patterns
(`first.last@domain`), use Hunter/Apollo, or scrape.

**Decision.** `pattern_guess` (patterns + MX + safe SMTP probe) as the default, free path.
`hunter` / `apollo` adapters are optional and config-gated. Every address is verified
(`email_status`) before it is eligible to send. A `suppression_list` is enforced at enqueue and at
send. `DELETE /contacts/{id}` performs hard erasure. EU-country contacts get stricter handling
(documented in `docs/compliance.md`).

**Rationale.** Keeps cost low, keeps a compliant paper trail, avoids sending to invalid/risky
addresses (protects the sending account).

**Alternatives.** Scrape emails from the web broadly (rejected: quality + legal); only use paid
enrichment (rejected: cost for a personal tool).

**Consequences.** Guessed emails have lower confidence; the operator chooses the confidence
threshold for sending. Compliance policy must be finalized before M4 ships.

---

## ADR-013 — Both send modes first-class; Manual is default; Bulk behind an opt-in flag with guardrails

**Status:** Accepted (user-confirmed)

**Context.** Cold-emailing at volume via Gmail risks spam-flagging and account suspension. The
operator wants responsible high-volume capability, not an artificial cap.

**Decision.** Implement Manual Approval mode and Bulk Automation mode as first-class. Default
`settings.outreach.default_mode = manual`. Bulk requires an explicit flag and always applies:
randomized send intervals, daily/hourly caps, warmup ramp, per-company cooldown queue, duplicate
detection, bounce/complaint auto-pause, reply-aware sequencing, and a global emergency stop.

**Rationale.** Gives the operator full control and a safe path to scale, matching their stated
preference, while defaults protect the account.

**Alternatives.** Manual only (rejected: operator wants bulk); bulk with only a hard cap (rejected:
insufficient protection); third-party sending ESP (possible future — see Open Questions).

**Consequences.** Significant guardrail logic in `domains/email`. Deliverability is partly an ops
concern (SPF/DKIM/DMARC, possibly a dedicated Workspace domain).

---

## ADR-014 — `jsonb` for evolving AI payloads; promote hot fields to columns

**Status:** Accepted

**Context.** Research output shape changes with prompts; some fields (stack, ai_domains) are
queried for filtering.

**Decision.** Store full research as `jsonb`; the research service copies frequently-filtered
facts onto `companies` columns.

**Rationale.** Schema flexibility for prompt iteration without migrations, plus indexable columns
for common queries.

**Alternatives.** Fully normalized research tables (rejected: migration per prompt tweak); pure
jsonb with no promotion (rejected: slow/awkward filtering).

**Consequences.** Small duplication; the promotion step must run on every research write.

---

## ADR-015 — REST API, versioned, problem+json errors

**Status:** Accepted

**Context.** The UI and n8n both consume the backend; the spec asks for a REST API.

**Decision.** REST under `/api/v1`, JSON envelopes (`{data, meta}`), RFC 9457 `problem+json`
errors, `Idempotency-Key` on non-idempotent POSTs, OpenAPI auto-generated and exported to
`docs/openapi.json` in CI.

**Rationale.** Simple, cacheable, matches spec, trivially consumed by n8n HTTP nodes.

**Alternatives.** GraphQL (rejected: overkill for one client + n8n; caching/complexity cost);
gRPC (rejected: poor fit for n8n and browsers).

**Consequences.** Some over-fetching; mitigated with field filters where it matters.

---

## ADR-016 — Frontend: Next.js App Router + TanStack Query + shadcn/ui

**Status:** Accepted (stack from spec)

**Context.** Spec names Next.js + Tailwind. Need data-heavy dashboards, tables, forms.

**Decision.** Next.js (App Router) + TypeScript, Tailwind, shadcn/ui components, TanStack Query
for server state. The frontend is a pure API client (no direct DB access).

**Rationale.** Matches spec; shadcn gives accessible primitives without a heavy component
library; TanStack Query handles caching/refetch for the dashboard.

**Alternatives.** Plain React SPA (lose SSR/routing niceties); a component kit like MUI
(heavier, harder to theme).

**Consequences.** Some Next.js server/client-component learning curve.

---

## ADR-017 — Monorepo layout

**Status:** Accepted

**Context.** Backend, frontend, infra, and docs evolve together for a solo dev.

**Decision.** One repo: `backend/`, `frontend/`, `infra/`, `docs/`. Shared CI. n8n workflows in
`infra/n8n/`.

**Rationale.** Atomic cross-cutting changes (API + UI + docs in one PR, as ROADMAP's DoD
requires); simpler tooling.

**Alternatives.** Polyrepo (rejected: coordination overhead for one person).

**Consequences.** CI must be path-aware to keep pipelines fast.

---

## ADR-018 — Soft delete only for `companies` and `contacts`

**Status:** Accepted

**Context.** A deleted company/contact would otherwise be re-imported by the next discovery run.

**Decision.** `deleted_at` on `companies` and `contacts`; partial indexes exclude soft-deleted
rows; discovery dedup treats a soft-deleted match as "known, skip". All other tables hard-delete.
GDPR erasure on a contact is a **hard** delete + suppression entry (overrides soft delete).

**Rationale.** Prevents re-discovery churn while keeping the model simple elsewhere.

**Alternatives.** Soft delete everywhere (rejected: every query needs a filter; bug-prone); hard
delete everywhere (rejected: re-import churn).

**Consequences.** Two deletion semantics; documented per table in `DATABASE.md`.

---

## ADR-019 — Email state machine lives in application code, not DB triggers

**Status:** Accepted

**Context.** `email_queue` transitions must emit domain events, write `email_events`, and be
unit-tested in isolation.

**Decision.** All transitions go through `domains/email/service.py`. No status-changing DB
triggers. `updated_at` maintenance is the only trigger.

**Rationale.** Testability, observability, and a single place to reason about safety rules
(caps, cooldown, suppression, pause).

**Alternatives.** Postgres triggers / state-machine extension (rejected: opaque, hard to test,
splits logic).

**Consequences.** Every write path must go through the service; direct repository status writes
are forbidden (enforced in review).

---

## ADR-020 — Synchronous SQLAlchemy, not async

**Status:** Accepted (M0)

**Context.** ARCHITECTURE.md named "SQLAlchemy 2.0 + Alembic" without specifying the driver
model. The same models and sessions are used by three runtimes: the FastAPI API, the `app.cli`
CLI, and Celery tasks.

**Decision.** Use **synchronous** SQLAlchemy 2.0 with the `psycopg` (v3) driver. FastAPI runs sync
path operations in a threadpool; Celery is sync natively; the CLI is sync. One `SessionLocal`,
one `get_db` dependency, one `session_scope` context manager.

**Rationale.** Async SQLAlchemy would force an async Celery integration (awkward, immature) or a
second sync session stack — i.e. two ways to talk to the DB. The workload is not
connection-bound at this scale; the simplicity and single mental model win. Migrating to async
later is possible but unlikely to be needed.

**Alternatives.** Async SQLAlchemy + asyncpg (rejected: Celery friction, dual stacks); an async
task runner like `arq` instead of Celery to keep everything async (rejected: ADR-007 already
chose Celery for maturity/tooling).

**Consequences.** Long DB calls consume a threadpool worker; keep the pool sized accordingly.
No `await session.execute(...)` — reviewers watch for accidental async DB patterns.

---

## ADR-021 — Compose bundles Postgres for local/self-hosted; production drops it for Supabase

**Status:** Accepted (M0)

**Context.** ARCHITECTURE.md §13 lists the compose services as api/worker/beat/redis/web/n8n and
notes "Postgres is Supabase (managed, external)". But the repo must be runnable by the operator
(and in CI) without a Supabase account, and hermetic tests need a real Postgres.

**Decision.** `infra/docker-compose.yml` includes a `db` (postgres:16) service and a one-shot
`migrate` service, in addition to the six. For production the `db` service is omitted (not
deployed) and `DATABASE_URL` points at Supabase; every other service is unchanged. CI uses its
own `postgres` service container, not compose.

**Rationale.** Batteries-included local DX and a Supabase-free test path, without diverging the
application code or the production topology.

**Alternatives.** A separate `docker-compose.local.yml` overlay (rejected for M0: more files, and
the common case is local); require Supabase for all environments (rejected: friction, offline
dev impossible).

**Consequences.** The documented default `docker compose up` starts 8 services, not 6. Production
deploy docs must explicitly exclude `db` and `migrate`-as-service (migrations run as a release
step). Noted in ROADMAP M0 and ARCHITECTURE §13.

---

## ADR-022 — M1 scope: defer `applications`, scoring, and the event bus

**Status:** Accepted (M1)

**Context.** ROADMAP M1 originally bundled the three core entities (companies, contacts, jobs)
with an `applications` lifecycle table + read-only pipeline board, a deterministic company
scoring rubric, and an in-process event-bus scaffold. The operator's M1 request named only the
three entities plus dedup, tests, and a management UI.

**Decision.** M1 ships **only** companies, contacts, jobs (full manual CRUD + dedup + UI) plus
the small supporting `company_sources` and `suppression_list` tables. Deferred:

| Deferred | To | Why |
|---|---|---|
| `applications` + `application_stage_history` + pipeline board | a later milestone (earliest M5) | The lifecycle has no data until outreach exists; an empty Kanban board is UI with nothing to show. |
| `domains/companies/scoring.py` (rubric → `discovery_score` / `priority`) | M2 | Only matters once discovery ingests companies at volume; manual entry sets priority by hand. `discovery_score` column already exists. |
| `core/events.py` event bus | the milestone that adds the first consumer (M2 or M9) | Adding an unused pub/sub scaffold now is speculative complexity. |
| duplicate `merge()` | when the UI needs it | `409 Conflict` + `existing_id` (open the existing record) covers M1. |

**Rationale.** Keeps M1 tightly scoped to what the operator asked for and to what has real data,
while still landing the reusable dedup engine that M2 depends on. Every deferred item is additive
and blocked by nothing.

**Alternatives.** Build all of ROADMAP M1 as written (rejected: `applications`/board/scoring would
be built against zero data and reworked once outreach and discovery exist).

**Consequences.** ROADMAP M1 scope section and TASKS M1 updated with the deferrals. A future
milestone must pick up `applications` before interview tracking (spec Feature 8) is meaningful.

---

## ADR-023 — Discovery: async fetch, synchronous persist

**Status:** Accepted (M2)

**Context.** ARCHITECTURE.md §5 shows `async def discover(...)`. Discovery fans out over ~7
providers, each making several HTTP calls - clearly I/O-bound and a good fit for async. But
ADR-020 keeps the whole persistence layer synchronous (one session model across API / CLI /
Celery), and calling sync SQLAlchemy from a running event loop blocks it.

**Decision.** Split the stage into two phases:

1. **Fetch (async).** `run_discovery` builds one `PoliteClient` (async `httpx`) and
   `asyncio.gather`s every provider's `discover()` into in-memory `RawCompany` lists.
2. **Persist (sync).** After all fetches complete, a plain synchronous section iterates the
   results and calls the M1 repositories / `CompanyService.ingest` / `JobService.ingest` on the
   normal sync session. No fetches run concurrently with persistence, so briefly blocking the loop
   is harmless.

`run_discovery` is `async`; the Celery task and CLI bridge with `asyncio.run()`. `run_discovery`
takes an optional `providers` list so tests inject fakes without the registry.

**Rationale.** Keeps `async` confined to `core/http` + `integrations/sources`, leaves the DB layer
untouched, and makes the persist logic trivially unit-testable with a sync session.

**Alternatives.** Fully async SQLAlchemy + `asyncpg` for the pipeline only (rejected: a second DB
stack, ADR-020); a thread pool of sync HTTP clients (rejected: less idiomatic, awkward per-host
rate limiting); `run_in_executor` for every DB call (rejected: noise for no benefit here).

**Consequences.** A very large discovery run holds all `RawCompany` objects in memory before
persisting - fine at personal scale; streaming persist per provider is a future option. The
per-provider `stage_run` timing reflects the persist phase, not the fetch.

---

## ADR-024 — ATS providers skip robots.txt; HTML providers honour it

**Status:** Accepted (M2)

**Context.** `PoliteClient` can check `robots.txt` before every GET. Greenhouse / Lever / Ashby
expose documented **public JSON APIs** (`boards-api.greenhouse.io`, `api.lever.co`,
`api.ashbyhq.com`); their `robots.txt` often blocks generic crawlers even though the API is meant
for programmatic use. The `yc` provider hits a static GitHub-pages JSON dataset.

**Decision.** ATS/aggregator providers pass `check_robots=False` for their API calls. HTML
providers - `careers_page`, `vc_portfolio`, and `rss` (feeds are often on marketing domains) -
leave the default `check_robots=True`, so a `Disallow` is respected and that page is skipped
(the provider isolates the error and the run continues as `partial`).

**Rationale.** Honour crawl directives where we are genuinely crawling pages; use documented APIs
as intended.

**Consequences.** If an ATS ever ships a machine-readable policy for its API host we should
revisit. The distinction is per-call, set by each provider, and easy to change.

---

## ADR-025 — LLM access over raw OpenAI-compatible REST; task routing with fallback

**Status:** Accepted (M3)

**Context.** M3 needs the `LLMProvider` interface from ADR-010 implemented for two vendors
(OpenAI, OpenRouter), plus model-per-task routing, a response cache + cost ledger, and a way to
run the whole research pipeline in CI and keyless local dev with **no network and no spend**.

**Decision.**
- Talk to both vendors over their shared `POST /chat/completions` JSON API using `httpx`
  (already a dependency) — no `openai` SDK. `OpenAICompatProvider` is the workhorse;
  `OpenAIProvider` / `OpenRouterProvider` only supply base URL + auth + headers.
- `LLMRouter` reads `settings["ai.model_routing"]` (`purpose → "<provider>:<model>"`) and
  `settings["ai.model_fallback"]`; transient errors (timeout / 429 / 5xx) retry with backoff,
  then fail over to the second route.
- A deterministic `EchoLLMProvider` returns schema-valid JSON and is selected automatically when
  no API key is configured or `AI_OFFLINE=true`.
- The response cache + cost ledger live in `domains/ai` (`llm_calls`), **not** in
  `integrations/llm`, so the import-linter "integrations must not import domains" contract holds;
  `pipelines/research` is the orchestrator that wires the pure router to the DB-backed ledger.
- `cache_key = sha256(prompt_version + "\n" + canonical_json(context))`; a hit costs $0 and
  writes no new ledger row (the `unique(cache_key)` constraint is the dedup).

**Rationale.** Thin, vendor-neutral, offline-testable; matches ADR-010's "no LangChain". Keeping
the ledger in a domain preserves the module boundaries.

**Alternatives.** Vendor SDKs (rejected: extra deps, weaker offline story); a cache in
`integrations/llm` (rejected: would need a DB session there, breaking the boundary);
LangChain/LiteLLM (rejected for v1: heavy for a single call shape).

**Consequences.** New env config: `OPENAI_API_KEY`, `OPENROUTER_API_KEY`, `*_BASE_URL`,
`AI_OFFLINE`. If a vendor diverges from the OpenAI wire format we add a dedicated adapter.
Structured-output enforcement uses `response_format: json_object` + one bounded repair retry.

---

## Open questions (to resolve before the dependent milestone)

| # | Question | Blocks | Leaning |
|---|---|---|---|
| Q1 | Final contact-data compliance policy (lawful basis, EU handling, opt-out wording, retention period). | M4 | Legitimate-interest + verify-before-send + suppression + 12-month retention for un-engaged contacts. Needs operator confirmation. |
| Q2 | Use a **dedicated Google Workspace domain** for outreach instead of a personal Gmail? Strongly reduces account-suspension blast radius and enables proper SPF/DKIM/DMARC. | M6 | Recommended. Cost ~$6/mo. |
| Q3 | Should bulk sending ever route through a transactional ESP (e.g. Resend/Postmark) instead of Gmail API, for deliverability + separation? Trade-off: replies then need inbox routing. | M7 | Keep Gmail for v1 (threading + replies are free); revisit if deliverability suffers. |
| Q4 | Paid enrichment (Hunter/Apollo) — budget approved? Which one? | M4 | Ship `pattern_guess` first; add one paid provider only if hit-rate is poor. |
| Q5 | Personalization-score threshold + rubric weights — need a small labelled set of "good/bad" emails to calibrate. | M5 | Start at 70/100; tune after 20 labelled examples. |
| Q6 | ~~News/context lookup for research~~ **Resolved (M3):** site fetch + tracked job descriptions + discovery `raw_payload` + optional Google News RSS (`ai.news_lookup_enabled`, no API key). Add a paid search API only if grounding proves weak. | M3 | ✅ done |
| Q7 | Interview stages (`screening/technical/hr/offer`) — entered manually by the operator, or parsed from replies? | M8/M10 | Manual via the pipeline board for v1; reply-parsing is a stretch. |

---

## New ADR template

```
## ADR-NNN — <short title>

**Status:** Proposed

**Context.** <what forces a decision>

**Decision.** <what we will do>

**Rationale.** <why this option>

**Alternatives.** <options considered and why rejected>

**Consequences.** <trade-offs, follow-ups, what this locks in or out>
```
