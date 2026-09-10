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

## ADR-012 — Contact email: verified-or-public only, never a bare guess

**Status:** Accepted (M4 — operator sign-off on Q1, 2026-09-09)

**Context.** Outreach needs a contactable email. Options: guess patterns
(`first.last@domain`), use Hunter/Apollo, or scrape. Q1 (compliance) resolved privacy-first:
*"Do not fabricate or guess email addresses. Only use publicly listed or independently verified
professional emails."*

**Decision.** Email resolution produces **candidates** with full provenance
(`{provider, confidence, verification_method, verification_status, verified_at, provenance}`) from
three sources: public listings on the company's own site (`public_page`), pattern inference
(`pattern`), and Hunter.io (`hunter`, config-gated). Apollo is a stub behind the same interface.
**Every candidate is verified** (syntax → MX → optional SMTP RCPT probe). A candidate is promoted
to the usable `contacts.email` **only** if it is (a) verified deliverable, or (b) taken verbatim
from a public listing. A bare pattern guess that cannot be verified is retained **only** as a
provenance candidate and is never send-eligible. All candidates are kept and ranked by
confidence — lower-confidence matches are not discarded. `suppression_list` is enforced at write
time and at send time. `DELETE /contacts/{id}` is a hard erasure + suppression tombstone. EU/UK
contacts (`companies.hq_country`) are gated `review_required` and never get an auto-promoted
pattern email. Full policy: `docs/compliance.md`.

**Rationale.** Protects data subjects and the sending account, keeps a defensible audit trail,
keeps cost near zero (free path first), and still lets the operator add paid providers later.

**Alternatives.** Bare `pattern_guess` as a send-eligible default (rejected by Q1: sending to an
unverified guessed address is not acceptable); scrape emails broadly (rejected: quality + legal);
paid-enrichment only (rejected: cost for a personal tool).

**Consequences.** Coverage is lower — some contacts will have no send-eligible email until the
operator adds one or a paid provider is enabled. The `email_candidates` jsonb column on `contacts`
holds the ranked provenance list; hot fields (`email`, `email_status`, `email_confidence`,
`email_source`, `email_verified_at`) are promoted from it.

---

## ADR-026 — Contact discovery = two provider registries (people-finding ⟂ email-enrichment)

**Status:** Accepted (M4)

**Context.** M4 must "find engineering decision-makers" *and* "discover and validate public work
emails", "support multiple providers with confidence scoring and provenance", and stay
"provider-agnostic so additional providers … can be added later without modifying the core
pipeline". These are two different jobs with different inputs.

**Decision.** Two independent ports + registries, mirroring `integrations/sources` (ADR-008):

- **`integrations/contacts/` — `ContactSourceProvider`** finds *people*. It takes a company +
  research context and yields `ContactCandidate` DTOs (name, role_title, profile URLs,
  `provenance`). v1 providers: `site_pages` (about/team/leadership heuristic scrape) and
  `job_postings` (names/roles surfaced in tracked JDs). Future: `crunchbase`, `github_org`, etc.
- **`integrations/enrichment/` — `EmailEnrichmentProvider`** finds *emails for a known person*.
  It takes `{first, last, full_name, domain, company}` and yields `EmailCandidate` DTOs. v1
  providers: `pattern` (name×domain permutations), `hunter` (Hunter.io, real, config-gated).
  Stub: `apollo`. Future: `pdl`, `clearbit`.
- **`EmailVerifier`** (pure, in `integrations/enrichment/verify.py`) does syntax → MX → optional
  SMTP probe. Modes `off` / `mx` / `smtp` from `settings["contacts.email_verification_mode"]`
  (default `mx`; SMTP off by default — a live RCPT probe can harm sender reputation). A
  `NullEmailVerifier` and a fake keep CI offline.

The pipeline (`pipelines/contact_discovery.py`) is the only orchestrator: fan-out people
providers → classify/score/dedup → for each contact fan-out enrichment providers → verify →
rank → promote → persist. Both registries are enabled/configured from `settings`
(`contacts.people_providers`, `contacts.enrichment_providers`, `providers.config`).

**Rationale.** Same plugin discipline that made discovery extensible; keeps compliance rules
(ADR-012) in one place (the pipeline), not scattered across providers; providers never touch the
DB.

**Alternatives.** One combined provider interface (rejected: conflates two concerns, forces every
provider to implement both); email logic inside `domains/contacts` (rejected: it is an external
integration and must be fakeable).

**Consequences.** Two small registries and a verifier port to maintain. `dnspython` (MX) and
`aiosmtplib` (SMTP probe) are new deps; SMTP is opt-in.

---

## ADR-027 — Outreach generation: per-type prompts, LLM-judge personalization score, regenerate-once

**Status:** Accepted (M5)

**Context.** M5 generates a cold email, a LinkedIn connection request, and two follow-ups per
contact, scores each for personalization, and regenerates weak drafts. It must reuse the M3 LLM
machinery (router, cache, ledger, budget, versioned prompts, offline echo) and must not implement
sending.

**Decision.**
- One versioned prompt per `outreach_type`: `outreach_cold_v1`, `outreach_linkedin_v1`,
  `outreach_followup_v1` (parametrised by follow-up number), plus `personalization_score_v1`
  (LLM-as-judge, fixed rubric). Same `prompts/` mechanism and `ai.prompt_versions` override as
  research.
- Generation inputs are assembled by `pipelines/outreach_gen.py`: `company_research` sections
  (overview / technical / hiring_intel / business_intel / why_this_company), the contact
  (role_category, seniority), and the operator `profile` (headline, summary, skills, projects).
- **Resume matcher** is deterministic (no AI): company `ai_domains` + research `technical.stack`
  + the matched job map to a `resumes.key`; fallback is the `is_default` resume.
- **Personalization score** (Q5): threshold `ai.personalization_threshold` = 70. On a
  sub-threshold score the pipeline regenerates **once**, feeding the failed checks back into the
  prompt, keeps the higher-scoring generation, and flags it `needs_review` if still `< 70`. Both
  generations, their scores, and the failed checks are stored (`outreach_messages` history +
  `score_breakdown`) for later prompt evaluation. Regeneration happens at most once per draft to
  bound cost.
- **Lifecycle**: `outreach_messages.status ∈ {draft, approved, rejected, superseded, sent}`. One
  active (`draft`/`approved`) message per `(company, contact, type)`; `regenerate` supersedes the
  prior. `sent` is set by M6, not here. `approve`/`reject` in M5 only move message status — the
  `email_queue` row is created in M6.
- **Conversation context**: `parent_message_id` links follow-ups (and later reply drafts) to the
  originating cold email, so M8 can load a thread's full outreach lineage.

**Rationale.** Mirrors ADR-010/025 exactly — no new integration surface, offline-testable,
cost-controlled. The one-regeneration rule was the operator's explicit choice (diminishing
returns, cost).

**Alternatives.** Unbounded regeneration until threshold (rejected: cost, diminishing returns);
a single mega-prompt for all types (rejected: worse quality, harder to version/evaluate);
deterministic template outreach (rejected: the whole point is personalization).

**Consequences.** Up to 3 LLM calls per draft (generate + score, then +1 regen). `resumes` and
`outreach_messages` tables land in `0007`. `applications` stays deferred (ADR-022) — M5 produces
drafts, not a tracked lifecycle.

---

## ADR-028 — Gmail sending: REST + Fernet-encrypted tokens; a Beat-owned dispatcher; manual approval enqueues

**Status:** Accepted (M6 — Q2 resolved: dedicated Google Workspace sending domain)

**Context.** M6 turns an approved outreach draft into a real email sent through Gmail, on a safe
schedule, fully audited, without risking account suspension. It must not implement replies,
follow-up automation, inbox sync, or bulk auto-send (M7/M8).

**Decision.**
- **Transport:** Gmail + OAuth2 over raw REST via `httpx` (`integrations/gmail`), no Google SDK —
  same rationale as ADR-025 (small surface, offline-fakeable, no transitive dep weight). Scopes:
  `gmail.send` + `gmail.readonly` now; watch/modify scopes are added in M8.
- **Q2 resolved:** outreach is sent from a **dedicated Google Workspace domain**
  (`GMAIL_SENDING_DOMAIN`), never a personal inbox — SPF/DKIM/DMARC and suspension blast-radius.
  The connected account and `profile.from_email` are validated against it at connect + enqueue.
- **Token storage:** `oauth_tokens` rows are **Fernet-encrypted at the application layer**
  (`core/crypto`, `TOKEN_ENCRYPTION_KEY`) — a DB dump never yields a usable token. A single Beat
  task refreshes the access token ahead of expiry so a send never stalls on auth.
- **State machine in code (ADR-019):** `email_queue` transitions live only in
  `domains/email/service.py`; every transition appends an `email_events` row. M6 uses
  `scheduled → sending → sent | failed`, plus `waiting_cooldown` (caps/window/company cooldown)
  and `cancelled`. `waiting_approval` + reply/follow-up states are in the enum but M6 doesn't
  drive them.
- **Dispatcher = Celery Beat, not n8n (ADR-007):** `drain_email_queue` every 2 min. Order:
  global pause → caps + window (`SendingPolicy`, a pure function) → promote cleared cooldowns →
  per row under `SELECT … FOR UPDATE SKIP LOCKED`: re-check guards → suppression re-check →
  `scheduled→sending` **committed before the network call** → Gmail send → `sent` (+ bump
  `companies.cooldown_until`) | transient-fail → `scheduled` with exponential backoff | exhausted
  → `failed`. n8n only *monitors* (`20-sending-monitor` alerts on `global_paused` / failures).
- **Manual Approval is the whole workflow:** `POST /outreach/{id}/approve` now **enqueues** —
  marks the message `approved` and creates the `email_queue` row directly in `scheduled` (or
  `waiting_cooldown`). Approval *is* the go-ahead; there is no separate queue-level approval step
  in manual mode. `POST /outreach/{id}/reject` cancels the queue row if one exists.
- **`send-now`** sets `force_send` + `scheduled_for = now`; the dispatcher then skips
  window/cap/cooldown for that row but still honours global pause **and** suppression.
- **Idempotency:** `email_queue.outreach_message_id` is `unique`; the row lock + the immediate
  `sending` commit make a redelivered Celery task a no-op; `enqueue` is a no-op on a live row.

**Rationale.** Beat (not n8n) owning the loop is ADR-007 — sending must survive n8n downtime.
Committing `sending` before the HTTP call trades a rare "stuck in sending after a crash" (visible,
recoverable) for never double-sending. A pure `SendingPolicy` keeps the caps/window/warmup rules
unit-testable without a DB.

**Alternatives considered.** A transactional ESP (Resend/Postmark) for deliverability — rejected
for v1 (Q3): Gmail gives threading + reply capture for free. DB-trigger state machine — rejected
(ADR-019). Synchronous send inside the approve request — rejected: no schedule/caps, poor failure
handling, blocks the API. A two-step approve (message → queue) — rejected as redundant for one
user; the enum keeps `waiting_approval` for bulk mode (M7).

**Consequences.** New tables `email_queue` + `email_events` and `oauth_tokens.email_address`
(migration `0008`). New env: `TOKEN_ENCRYPTION_KEY`, `GOOGLE_CLIENT_ID/SECRET`,
`GOOGLE_OAUTH_REDIRECT_URI`, `GMAIL_SENDING_DOMAIN`. New Beat tasks `drain_email_queue` (2 min)
and `refresh_gmail_token` (30 min). Bulk spread, warmup enforcement beyond the cap ramp, bounce
auto-pause, and reply-aware pausing are M7/M8.

---

## ADR-029 — Bulk Automation extends the M6 dispatcher; siblings serialize, never drop

**Status:** Accepted (M7)

**Context.** Bulk mode must schedule many emails responsibly (randomized timing, caps, one
contact per company per cooldown) without a second sending loop and without ever discarding an
email for cooldown (ADR-009). Bounces must feed suppression and, in bulk, trip a safety stop.

**Decision.**
- **No new loop.** Bulk mode is a *scheduling* concern: `POST /email-queue:bulk-enqueue` picks
  every `approved` email draft with no live queue row and enqueues it in `bulk` mode. The M6 Beat
  dispatcher sends them unchanged.
- **`plan_slots`** (pure, in `domains/email/policy`) spreads N sends: from the next window open,
  each `uniform(min_gap_seconds, max_gap_seconds)` after the last, rolling to the next window
  when one closes, never exceeding the **warmup-effective** daily cap per local calendar day.
  Seeded RNG → deterministic in tests. `dry_run` returns the projected timeline for the UI.
- **Company serialization.** `enqueue` puts a row in `waiting_cooldown` when the company is
  `queue_paused`, still inside its `cooldown_until` window, **or already has a live queue row**
  (`company_serialize`). `promote_cooldown_rows` promotes **at most one** row per company and
  only when that company has no `scheduled`/`sending` row — so siblings drain one per cooldown
  window, automatically. Queue-count is conserved (a test asserts it).
- **Mode resolution.** `sending.mode_overrides` (`{"company:<id>": …, "priority:dream": …}`)
  wins over `sending.default_mode` (default `manual`).
- **Bounce handling** (`domains/email/bounce.BounceService`, shared with M8): a bounce marks the
  contact `bounced`, suppresses the address, cancels its non-terminal rows, and re-checks the
  rolling bounce rate (`bounce_rate_window_hours`, `bounce_rate_min_sample`,
  `bounce_rate_pause_threshold`) — over threshold ⇒ `sending.global_paused = true` + a
  `sending_auto_paused` log. The dispatcher calls it for a permanent send failure that
  `looks_like_bounce`.

**Rationale.** Reusing the dispatcher keeps one code path for caps/window/suppression/idempotency
(ADR-028). Serializing at enqueue + a one-per-company promotion cap is simpler and safer than
computing a global send calendar up front, and it degrades gracefully if the operator adds rows
mid-run.

**Alternatives.** A dedicated bulk scheduler task computing a fixed calendar (rejected: brittle,
duplicates dispatcher logic). Dropping cooldown-blocked siblings (rejected by ADR-009).

**Consequences.** New settings (`sending.mode_overrides`, `sending.bounce_rate_window_hours`,
`sending.bounce_rate_min_sample`), a `company_serialize` / `reply_pause` `cooldown_reason`
vocabulary, `POST /email-queue:bulk-enqueue` + `/reorder`. No schema change (settings seed only,
in migration `0009`).

---

## ADR-030 — Replies via polling; a shared queue↔thread state machine; follow-ups re-enter the queue

**Status:** Accepted (M8)

**Context.** Inbound replies must be detected, classified, and drive status + follow-up
behaviour: a genuine reply stops the follow-up sequence and pauses the company's queue; OOO
auto-replies must not; NDRs feed the bounce handler. Follow-ups fire on a timer when nothing came
back. Everything must stay idempotent, resumable, and auditable.

**Decision.**
- **Ingestion = polling, not Pub/Sub (for v1).** `pipelines/reply_scan` (`reply-scan:run`,
  n8n 15-min cron) reads from `gmail_sync_state.history_id` via `users.history.list`, falling back
  to `users.messages.list q=replies.poll_query` the first time. Idempotent on
  `inbound_messages.gmail_message_id`; resumable via the stored history id. Gmail `users.watch` +
  Pub/Sub is a future optimisation behind the same `GmailClient` port.
- **Threading.** The dispatcher's `mark_sent` also calls `ThreadService.record_outbound` →
  upsert `threads` on `gmail_thread_id`, set `status = awaiting_reply`,
  `next_followup_at = sent_at + followups.gap_days_1`. Inbound is matched by `gmail_thread_id`.
- **Classification** (`domains/threads/classify`, rules first): `is_auto_reply` (OOO:
  `Auto-Submitted` header, "automatic reply"), NDR (`mailer-daemon`/`postmaster`,
  `X-Failed-Recipients`, "Delivery Status Notification"), then intent ∈ `{positive, question,
  not_now, rejection, referral, other}`. `replies.classifier_llm_enabled` gates an optional cheap
  LLM pass on ambiguous cases; it never overrides the auto-reply / NDR verdict. Offline echo
  returns a deterministic stub.
- **Reply-aware sequencing.** A genuine inbound → thread `replied` (`closed_reason=replied`,
  `next_followup_at=null`); the originating queue row `sent → replied`; **every non-terminal
  queue row for that company → `waiting_cooldown(reply_pause)`** (a `queue_paused_by_reply`
  event). `reply_pause` rows are **never** auto-promoted — only `POST /threads/{id}/resume-queue`
  (or `/cancel-queue`). A `reply_draft` outreach message is generated for
  `positive`/`question`/`referral`, manual-send only.
- **Follow-ups** (`pipelines/followups`, `followups:run`): threads `awaiting_reply` with
  `next_followup_at ≤ now` and `followups_sent < max` → take the pre-generated `follow_up_{n}`
  draft (M5 makes it; `generate_followup` is the fallback), auto-approve, **enqueue via the same
  `EmailQueueService.enqueue`** (bulk/manual per company mode, `parent_message_id` set so the
  dispatcher threads it into the original Gmail thread). `followups_sent += 1`;
  `next_followup_at = now + gap_days_2` then `null`. A thread with `followups_sent ≥ max` and
  `last_outbound_at < now - followups.close_grace_days` → `closed(max_followups)`, its cold row
  `sent → closed`.
- **`email_queue` transitions added:** `sent → replied`, `sent → closed`, and
  `<non-terminal> → waiting_cooldown(reply_pause) → scheduled`. `mark_closed` allows a `sent` row
  (unlike cancel).

**Rationale.** Polling has no GCP-project dependency and the single-user volume is tiny; the port
keeps Pub/Sub a drop-in later. Routing follow-ups back through `enqueue` means one set of
caps/cooldown/suppression rules and free Gmail threading. Rules-first classification is
debuggable and offline-testable; the LLM is advisory only, so a bad model call can never turn an
OOO into a "genuine reply" that pauses a queue.

**Alternatives.** Pub/Sub webhook now (rejected: infra weight for v1). A separate follow-up
sender (rejected: duplicates the dispatcher). Auto-sending reply drafts (rejected: replies are
high-stakes and cheap to review).

**Consequences.** New tables `threads` + `inbound_messages` (migration `0009`), `reply_draft_v1`
prompt, `pipelines/reply_scan` + `pipelines/followups` + their `/pipeline/stages/*:run`
endpoints + Celery tasks + CLI, `/threads*` API, `GET /analytics/outreach`, n8n
`20-reply-and-followups`, the Conversations UI. Pub/Sub, the intent-classifier LLM prompt, and
richer analytics (weekly rollup) remain for later milestones.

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

## ADR-031 — Synchronous in-process event bus; notifications delivered out-of-band by Beat

**Status:** Accepted (M9)

**Context.** M9 needs "the user is notified of the events that matter". ADR-022 deferred the event
bus "until its first consumer" — M9's `notifications` domain is that consumer, and M10's
`activity_log` is the second. Emitters (pipeline stages, `domains/email`, `domains/threads`) already
own a `Session` inside a transaction; a notification must not be lost if the process dies, and a slow
Telegram webhook must never block or roll back the business write.

**Decision.**
- `app/core/events.py`: a tiny `EventBus` (`subscribe(name|"*", handler)`, `publish(event, session)`).
  `core` stays a leaf — it imports only stdlib + sqlalchemy. 14 event constants +
  `HIGH_SIGNAL_EVENTS`.
- Handlers run **synchronously in the emitter's transaction** and must not raise (the bus catches +
  logs). So an `activity_log` row and a `notifications` row commit atomically with the change that
  produced them, or not at all.
- Consumers are registered once in `app/wiring.py`, called by both the FastAPI factory and the
  Celery app, so events from a request or a task are both handled.
- **Delivery is a separate Beat loop** (`deliver_notifications`, 60 s) — mirrors the M6 dispatcher
  (ADR-019/028). `record` only writes `pending` rows; the loop calls the channel adapter, moving
  each row `sent` / `retrying` (exp. backoff, cap 1 h) / `failed` (at `max_attempts`) / `skipped`
  (channel unconfigured). Survives n8n downtime; retries survive a restart.
- Routing: `settings["notifications.routes"]` is a per-event → `[channel]` matrix; an event with no
  explicit route falls back to `notifications.default_channels` **iff** it is a `HIGH_SIGNAL_EVENTS`
  member. A 6 h `payload["dedup"]` window collapses duplicates.
- `integrations/notify/{telegram,discord,email_channel}` wrap raw `httpx` (no SDKs, matching
  ADR-025); the email channel receives a `GmailSendCtx` from the caller so `integrations/notify`
  never imports `domains/email`. Typed errors (`NotifyTransient`/`Permanent`/`Config`) drive
  retry-vs-fail.

**Alternatives.** Celery-task-per-event (rejected: overkill, ordering + transaction headaches);
DB `LISTEN/NOTIFY` (rejected: another moving part for a single-user app); deliver inline in the
request (rejected: a webhook timeout would fail the pipeline write).

**Consequences.** New env: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `DISCORD_WEBHOOK_URL`,
`NOTIFY_EMAIL_TO`. `interview_scheduled` has no automatic emitter — it fires when the operator sets a
thread's sentiment to `interested` (documented limitation; reply-parsing is a stretch, see Q7).

---

## ADR-032 — `activity_log` as the event bus's 2nd consumer; `reports` idempotent on period key

**Status:** Accepted (M10)

**Context.** M10 needs a searchable activity timeline, a dashboard whose numbers reconcile with the
raw tables, daily/weekly/monthly summaries, and CSV export — without a heavy denormalised store.

**Decision.**
- `activity_log`: one row per domain event (`record_activity`, subscribed to `"*"`). A lowercased
  `search` = `"title summary"` column with a **pg_trgm GIN index** backs `GET /analytics/timeline`
  (ILIKE, base64 `[occurred_at, id]` cursor). This avoids a UNION across a dozen domain tables.
- `AnalyticsService` is **read-only** — every dashboard number is a `COUNT`/`date_trunc` over the
  live domain tables, so the dashboard and the tables can never drift. `/dashboard/summary`,
  `/analytics/{funnel,activity,discovery,research,queue,gmail,events}`.
- `reports` (unique `(kind, period_key)`): `pipelines/reporting.generate_report` upserts, so
  re-running `daily-report:run` the same day mutates one row. Markdown rendered from the period's
  `activity_log` counts + a dashboard snapshot. New stage `daily-report` + Celery task +
  `30-daily-report.json` cron.
- The M3 `/analytics/ai-spend` and M8 `/analytics/outreach` endpoints stay where they are
  (`api/v1/analytics.py`); the new dashboard router is additive.
- CSV export streams via `csv.writer` + a re-used `StringIO` (constant memory); 8 datasets.

**Alternatives.** A materialised metrics table refreshed on a timer (rejected: reconciliation bugs,
staleness); a search service / tsvector FTS (rejected: pg_trgm ILIKE is enough for one operator's
timeline and needs no query parsing).

**Consequences.** `activity_log` grows unbounded — M11 adds a retention purge. `date_trunc` series
are computed on each request; fine at single-user scale.

---

## ADR-033 — Production hardening: in-process circuit breakers, a DB dead-letter queue, Idempotency-Key replay

**Status:** Accepted (M11)

**Context.** M11 makes v1.0 resilient without adding infrastructure. Three gaps: (1) a hostile or
dead upstream (LLM / Gmail / a notification webhook) makes every call time out and burns the whole
batch budget; (2) a Celery task that exhausts its retries vanishes — the failure is logged but not
requeryable or requeueable; (3) n8n retries a `POST /stages/{stage}:run` on a network blip and
double-triggers the work.

**Decision.**
- **`core/resilience.py`** — a `tenacity`-backed `retry_async` + a process-local `CircuitBreaker`
  (open after N consecutive failures, half-open after a cooldown, single probe call). `count_as_failure`
  narrows which exceptions trip it (transient/timeout only, not a malformed-response error). Wrapped
  around the LLM router (per provider key), the Gmail dispatcher send, and each notification channel.
  Leaf module — no app imports. State is process-local (fine for the single container; move to Redis
  if ever scaled out) and observable via `all_breakers()` → `/metrics` + `/admin/diagnostics`.
- **`dead_letter_tasks`** + `DeadLetterService`. Pipeline-stage tasks run on a `ResilientTask` base:
  `autoretry_for` a fixed set of infra errors (`OperationalError`, `DBAPIError`, redis connection /
  timeout) with exponential backoff; `on_failure` writes the task name + args + traceback to
  `dead_letter_tasks`. `RunCancelled` is excluded (operator action, not a fault). Requeue is gated by
  a **fixed task-name allow-list** so it is not an arbitrary-execution primitive.
  `/admin/dead-letters*` (owner) + a `/ops` UI page.
- **`idempotency_keys`** + `IdempotencyService`. `POST /stages/*:run` all route through one
  `_trigger()` helper: `lookup(Idempotency-Key, method, path)` after auth → a hit replays the stored
  `202` envelope without re-triggering; on a miss the key is `store()`d **in the same transaction**
  that creates the `pipeline_runs` row, so the key and the side effect commit atomically. Scoped to
  `(key, method, path)` — the same value on another route is independent. Swept by the retention job.
- **Metrics** without `prometheus_client`: `MetricsService` produces the exposition text and a JSON
  snapshot by hand (all gauges) — queue depth, send rate, AI spend MTD, notification/pipeline
  failures, dead-letter depth, breaker state.
- **Optional OpenTelemetry** (`core/observability.py`) — inert unless `OTEL_ENABLED` **and** the
  `otel` extra is installed; auto-instruments FastAPI / httpx / SQLAlchemy / Celery over OTLP.
- **API rate limiting** (`core/ratelimit.py`) — token-bucket ASGI middleware keyed by bearer token
  (or client IP), `/health` exempt, `429` + `problem+json` + `Retry-After`. Generous defaults; trips
  only on a runaway client.

**Alternatives.** A real message-queue DLX / Celery's `task_reject_on_worker_lost` alone (rejected:
no requeue tooling, no visibility); `pybreaker` (rejected: another dep for ~40 lines); Redis-backed
idempotency (rejected: the DB row already exists, one write is cheaper than a round-trip);
`prometheus_client` / `slowapi` (rejected: the hand-rolled versions are tiny and dependency-free).

**Consequences.** New tables `dead_letter_tasks`, `idempotency_keys` (migration `0011`). New optional
extra `[otel]`. Breaker + rate-limit state does not survive a container restart (acceptable).

---

## ADR-034 — Data-retention purge as a pipeline stage; unengaged contacts hard-deleted + suppressed

**Status:** Accepted (M11)

**Context.** `docs/compliance.md` commits to a 12-month retention limit for un-engaged contacts, and
`activity_log` / `llm_calls` / `company_sources.raw_payload` grow without bound. This needs a
bounded, tunable, auditable purge that can never run away.

**Decision.**
- **`pipelines/retention.py`** + a `retention:run` stage (same shape as every other stage — n8n
  `40-retention` at 03:00 is primary, a Beat job at 03:17 is the fallback). Each step is one bounded
  `DELETE`/`UPDATE` over one table: `activity_log` / `llm_calls` / `pipeline_runs` past their TTL;
  `company_sources.raw_payload` **nulled** (row + provenance kept, blob dropped); terminal
  `notifications`; `idempotency_keys`; and **unengaged contacts** (no `outreach_messages`, no
  `threads`, `created_at` older than `retention.unengaged_contact_days`, default 365) **hard-deleted**
  with a `suppression_list` entry (`reason=retention`) so re-discovery cannot re-add them.
- Windows come from `settings["retention.*"]` and are **floored** in code (min 7 days / 1 hour /
  90 days for contacts) so a fat-fingered `0` cannot wipe a table.
- **`suppression_list` is never touched** by the purge — it is the enforcement record.
- `dry_run` reports the counts without writing. Every run is a `pipeline_runs` row with per-table
  counts in `stats`.
- GDPR data-subject flows live in `domains/ops/gdpr.py`: `GET /gdpr/export?email=` (Subject Access
  Request — everything the system holds about an address) and `POST /gdpr/erase` (hard-delete every
  matching contact + suppress). `DELETE /contacts/{id}?suppress=true` remains the per-contact path.
- New `SuppressionReason.RETENTION`; migration `0011` widens the `suppression_list` reason CHECK.

**Alternatives.** A cron `DELETE` in SQL (rejected: no dry-run, no audit trail, no floor);
soft-deleting unengaged contacts (rejected: they would still be re-discovered, and compliance wants
them gone); a separate `gdpr` domain (rejected: `ops` already owns the operational plumbing).

**Consequences.** Nightly writes. The unengaged-contact purge is destructive and irreversible by
design — the floor + `dry_run` + count-asserting tests are the guardrails.

---

## Open questions (to resolve before the dependent milestone)

| # | Question | Blocks | Leaning |
|---|---|---|---|
| Q1 | ~~Final contact-data compliance policy~~ **Resolved (M4, 2026-09-09):** privacy-first — public data only, provenance on everything, **no guessed emails ever used** (verified-or-public only), verify-before-send, suppression at write + send, opt-out line in every email, EU/UK `review_required` gate, 12-month retention for un-engaged contacts. See `docs/compliance.md` + ADR-012 (now Accepted). | M4 | ✅ done |
| Q2 | ~~Use a **dedicated Google Workspace domain** for outreach instead of a personal Gmail?~~ **Resolved (M6):** yes — `GMAIL_SENDING_DOMAIN`; the connected account + `profile.from_email` are validated against it. Tokens are Fernet-encrypted at rest; the Beat dispatcher owns sending (ADR-007). See ADR-028. | M6 | ✅ done |
| Q3 | ~~Route bulk sending through a transactional ESP instead of the Gmail API?~~ **Resolved (M7):** keep Gmail for v1 — threading + reply capture are free (ADR-029/030). Revisit only if deliverability suffers; the `GmailClient` port makes an ESP adapter additive. | M7 | ✅ done |
| Q4 | ~~Paid enrichment (Hunter/Apollo)~~ **Resolved (M4):** ship `pattern` + MX/SMTP verification and a **fully functional Hunter.io** provider (disabled unless an API key is configured); Apollo stays a stub behind `EmailEnrichmentProvider`. Multiple providers → rank by confidence, keep all candidates with provenance. Pipeline stays provider-agnostic (ADR-026). | M4 | ✅ done |
| Q5 | ~~Personalization-score threshold + rubric weights~~ **Resolved (M5):** threshold 70/100 with **one** automatic regeneration (failed checks fed back into the prompt, keep the higher score, flag `needs_review` if still low). Store both generations + scores + failure reasons for prompt eval. See ADR-027. | M5 | ✅ done |
| Q6 | ~~News/context lookup for research~~ **Resolved (M3):** site fetch + tracked job descriptions + discovery `raw_payload` + optional Google News RSS (`ai.news_lookup_enabled`, no API key). Add a paid search API only if grounding proves weak. | M3 | ✅ done |
| Q7 | ~~Interview stages — entered manually, or parsed from replies?~~ **Resolved (M10):** manual — the operator sets a thread's sentiment to `interested`, which emits `interview_scheduled`. Reply-parsing stays a stretch (ADR-031/032). | M8/M10 | ✅ done |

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
