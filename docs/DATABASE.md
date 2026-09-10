# DATABASE.md

Database design for **AI Internship Hunter**. Engine: **Supabase PostgreSQL 15+**. ORM:
SQLAlchemy 2.0, migrations via Alembic. Single-user system `[ADR-001]` — no `user_id` columns on
domain tables.

Conventions:

- All tables: `id uuid primary key default gen_random_uuid()`, `created_at timestamptz not null
  default now()`, `updated_at timestamptz not null default now()` (trigger-maintained).
- Soft delete via `deleted_at timestamptz` only where re-discovery churn matters (`companies`,
  `contacts`). Everything else hard-deletes.
- Enumerated sets that are **stable** use native `enum` types; sets expected to **evolve** use
  `text` + `check` or a lookup table.
- Timestamps always `timestamptz` (UTC). Money as `numeric(10,4)`.
- Extensions: `pgcrypto` (uuid), `pg_trgm` (fuzzy name match), `citext` (emails/domains),
  `unaccent`.

---

## 1. Entity overview

```mermaid
erDiagram
    companies ||--o{ company_sources : "seen at"
    companies ||--o{ jobs : has
    companies ||--o{ contacts : employs
    companies ||--|| company_research : "current"
    companies ||--o{ company_research_versions : history
    companies ||--o{ outreach_messages : targets
    companies ||--o{ email_queue : targets
    companies ||--o{ threads : "conversation with"
    companies ||--|| applications : "tracked as"
    contacts  ||--o{ outreach_messages : "addressed to"
    contacts  ||--o{ email_queue : "addressed to"
    contacts  ||--o{ threads : with
    outreach_messages ||--|| email_queue : "delivered by"
    outreach_messages ||--o{ outreach_messages : "follow-up of"
    email_queue ||--o{ email_events : logs
    threads ||--o{ inbound_messages : contains
    resumes ||--o{ outreach_messages : "attached to"
    pipeline_runs ||--o{ stage_runs : contains
```

---

## 2. Core domain tables

### `companies`

| column | type | notes |
|---|---|---|
| id | uuid pk | |
| name | text not null | display name |
| slug | citext unique not null | normalized, for URLs |
| domain | citext unique | registrable domain (publicsuffix), `null` if unknown |
| website | text | |
| careers_url | text | |
| linkedin_url | text | |
| location | text | free text as discovered |
| hq_country | text | ISO-2, for GDPR routing |
| size_bucket | text check in ('1-10','11-50','51-200','201-500','501-1000','1000+') | nullable |
| funding_stage | text check in ('pre-seed','seed','series-a','series-b','series-c+','public','bootstrapped','unknown') | default 'unknown' |
| ai_domains | text[] | e.g. `{llm,rag,cv}` — controlled vocab in app |
| hiring_status | text check in ('actively-hiring','some-roles','no-roles','unknown') | default 'unknown' |
| has_internships | boolean | nullable = unknown |
| discovery_score | numeric(5,2) | 0–100, from deterministic rubric |
| priority | company_priority enum ('dream','high','normal','low') | default 'normal' |
| status | company_status enum ('discovered','researching','researched','contact_pending','ready','in_outreach','engaged','paused','closed') | default 'discovered' |
| cooldown_until | timestamptz | company-level send cooldown `[ADR-009]` |
| queue_paused | boolean not null default false | set when a reply pauses the company queue |
| first_source_key | text | provider that first surfaced it |
| notes | text | user notes |
| created_at / updated_at / deleted_at | timestamptz | |

**Indexes**
- `unique (domain) where domain is not null and deleted_at is null`
- `unique (slug)`
- `index (status, priority)` — dashboard filters
- `index (cooldown_until) where cooldown_until is not null`
- `gin (name gin_trgm_ops)` — fuzzy dedup on discovery
- `gin (ai_domains)`
- `index (deleted_at)`

**Reasoning** — `domain` is the strongest natural key for dedup; `slug`+trigram name index catch
the domain-less cases. `status` is a coarse lifecycle for the company (distinct from
`applications.stage`, which tracks *your* progress). `cooldown_until` + `queue_paused` on the
company row let the dispatcher filter in one indexed predicate rather than joining the queue.

### `company_sources`

Every place a company/job was observed. Preserves provenance and powers "seen again" freshness.

| column | type | notes |
|---|---|---|
| id | uuid pk | |
| company_id | uuid fk → companies | |
| source_key | text not null | 'greenhouse','yc','vc:accel',... |
| external_id | text | provider's stable id |
| url | text | |
| raw_payload | jsonb | trimmed raw record; retention-capped |
| first_seen_at | timestamptz not null default now() | |
| last_seen_at | timestamptz not null default now() | bumped on re-observation |

**Indexes**: `unique (source_key, external_id) where external_id is not null`,
`index (company_id)`, `index (last_seen_at)`.

### `jobs`

| column | type | notes |
|---|---|---|
| id | uuid pk | |
| company_id | uuid fk → companies | |
| title | text not null | |
| url | text unique not null | canonical posting URL |
| ats_provider | text | 'greenhouse','lever','ashby',... |
| ats_job_id | text | |
| location | text | |
| is_remote | boolean | |
| employment_type | text | 'full-time','internship','contract',... |
| is_internship | boolean not null default false | classifier output (title + description) |
| is_early_career | boolean not null default false | new-grad / junior |
| description | text | |
| description_hash | text | sha256, dedup + change detection |
| posted_at | timestamptz | |
| discovered_at | timestamptz not null default now() | |
| status | text check in ('open','closed','unknown') default 'open' | |

**Indexes**: `unique (url)`, `unique (ats_provider, ats_job_id) where ats_job_id is not null`,
`index (company_id, is_internship, status)`, `index (status, posted_at desc)`.

### `contacts`

| column | type | notes |
|---|---|---|
| id | uuid pk | |
| company_id | uuid fk → companies | |
| full_name | text not null | |
| first_name / last_name | text | parsed |
| role_title | text | raw title |
| role_category | role_category enum ('founder','co_founder','cto','vp_engineering','head_engineering','engineering_manager','ai_lead','ml_lead','hiring_manager','recruiter','other') | classifier |
| seniority | text check in ('c_level','vp','director','lead','manager','senior','mid','unknown') | default 'unknown' |
| is_decision_maker | boolean not null default false | derived from role_category |
| linkedin_url | text | |
| github_url | text | |
| email | citext | promoted only when **independently verified or publicly listed** (compliance.md) |
| email_source | text | 'public_page','pattern','hunter','apollo','manual','reply' |
| email_status | email_status enum ('unknown','guessed','verified','risky','bounced') | default 'unknown'; `guessed` = candidates exist but none usable |
| email_confidence | numeric(4,3) | 0–1 |
| email_verified_at / email_verification_method | timestamptz / text | last successful verification |
| email_candidates | jsonb not null default `[]` | **[M4]** ranked, deduped evidence trail `[{email, provider, confidence, verification_method, verification_status, verified_at, provenance}]` |
| provenance | jsonb not null default `[]` | **[M4]** where the person was found `[{source_key, url, note, seen_at}]` |
| discovery_source | text | **[M4]** the people-provider key |
| review_status | text check in ('ok','review_required','cleared') | **[M4]** EU/UK contacts held `review_required` until the operator clears them |
| discovery_score | numeric(5,2) | contact priority |
| notes | text | |
| created_at / updated_at / deleted_at | timestamptz | |

**Indexes**
- `unique (linkedin_url) where linkedin_url is not null and deleted_at is null`
- `unique (company_id, lower(immutable_unaccent(full_name))) where deleted_at is null` — same-name
  dedupe. `unaccent()` is not `IMMUTABLE`, so migration `0003` adds an `immutable_unaccent(text)`
  SQL wrapper for use in the index; the service also collapses internal whitespace in `full_name`
  on write so the index behaves predictably.
- `unique (email) where email is not null and deleted_at is null`
- `index (company_id, role_category)`
- `index (email_status)`, `index (review_status)`, `index (deleted_at)`

**Reasoning** — LinkedIn URL is the best natural key; name+company is the fallback. `email_status`
gates sending: only `verified` is eligible (M4/ADR-012 tightened this — a bare pattern guess is
never sent). `is_decision_maker` is denormalized for fast dashboard counts. `email_candidates` +
`provenance` keep the full audit trail even when nothing is promoted.

### `suppression_list`

Hard block on ever contacting an address/domain (bounce, opt-out, manual).

| column | type | notes |
|---|---|---|
| id | uuid pk | |
| value | citext not null | email or `@domain` |
| kind | text check in ('email','domain') not null | |
| reason | text check in ('bounce','complaint','opt_out','manual','gdpr','retention') not null | `retention` = M11 unengaged-contact purge (`0011`) |
| created_at | timestamptz | |

**Index**: `unique (value)`. **Never** deleted by the retention job — this is the enforcement record.

---

## 3. Research tables

*Created in `0005_m3_research` (M3). Sections are `jsonb` because the shape evolves with prompts
(ADR-010 / ADR-025); the research service promotes hot facts onto `companies`.*

### `company_research` (current, one per company)

| column | type | notes |
|---|---|---|
| id | uuid pk | |
| company_id | uuid unique fk → companies | one active row |
| model | text not null | |
| prompt_version | text not null | |
| overview | jsonb not null | `{what_they_build, industry, products[]}` |
| technical | jsonb not null | `{ai_focus, technologies[], products[], stack[]}` |
| hiring_intel | jsonb not null | `{internship_openings[], recent_hiring, growth}` |
| business_intel | jsonb not null | `{funding, investors[], recent_news[], growth}` |
| candidate_fit | jsonb not null | `{summary, match_points[], gaps[]}` |
| why_this_company | jsonb not null | `{bullets[]}` |
| sources | jsonb not null | `[{url, title, used_for}]` |
| tokens_used | int | |
| cost_usd | numeric(10,4) | |
| confidence | numeric(4,3) | model-reported / heuristic |
| generated_at | timestamptz not null default now() | |

**Indexes**: `unique (company_id)`, `gin (technical jsonb_path_ops)` (query "who uses RAG"),
`index (generated_at)`.

### `company_research_versions`

Append-only history. Same columns as `company_research` minus the unique constraint, plus
`superseded_at`. Lets you diff how research changed and roll back a bad prompt version.

**Reasoning for jsonb** — the research shape evolves with prompts; forcing columns would mean a
migration per prompt tweak. Hot, queryable facts (stack, ai_domains) are *also* promoted onto
`companies` by the research service so filtering does not require jsonb scans.

---

## 4. Outreach & delivery

### `resumes`

| column | type | notes |
|---|---|---|
| id | uuid pk | |
| key | text unique not null | one of 'llm','robotics','cv','nlp','backend','ml-infra','general' (matcher vocab) |
| label | text not null | |
| storage_path | text not null | opaque object key behind `ResumeStorage` (local dir or Supabase Storage bucket) |
| file_name | text not null | |
| content_type / size_bytes | text / int | |
| tags | text[] not null default `{}` | matching hints |
| is_default | boolean not null default false | fallback when no match |
| created_at / updated_at | timestamptz | `updated_at` trigger |

Partial unique `where is_default` (one default). Added in migration `0007_m5_outreach`.

### `outreach_messages` (content)  — migration `0007_m5_outreach`

| column | type | notes |
|---|---|---|
| id | uuid pk | |
| company_id | uuid fk → companies (cascade) | |
| contact_id | uuid fk → contacts (cascade) | nullable |
| type | text check in ('cold_email','linkedin_request','follow_up_1','follow_up_2','reply_draft') | text + CHECK, not a native enum — the vocab may still evolve (ADR-027) |
| channel | text check in ('email','linkedin') not null | |
| parent_message_id | uuid fk → outreach_messages (set null) | follow-ups link to the originating cold email |
| status | text check in ('draft','approved','rejected','superseded','sent') | default 'draft'; `sent` is set by M6 only |
| subject | text | null for linkedin_request |
| body | text not null | |
| resume_id | uuid fk → resumes (set null) | matched attachment (null for LinkedIn) |
| personalization_score | int | 0–100 (LLM-judge) |
| score_breakdown | jsonb not null default `{}` | `{checks:[{label,passed}], notes}` |
| generations | jsonb not null default `[]` | full trail `[{attempt, trigger, model, score, checks, failed, notes, ...}]` for prompt eval |
| needs_review | boolean not null default false | score `< ai.personalization_threshold` after the one regeneration |
| model / prompt_version | text | recorded per artifact (ADR-010) |
| edited_by_user | boolean not null default false | set by `PATCH /outreach/{id}` |
| reject_reason | text | |
| created_at / updated_at | timestamptz | `updated_at` trigger |

**Indexes**: `index (company_id, contact_id, type)`,
`unique (company_id, contact_id, type) where status in ('draft','approved')` — one active
message per target/type, `index (status)`, `index (parent_message_id)`.

### `email_queue` (delivery state machine `[ADR-013]`)

| column | type | notes |
|---|---|---|
| id | uuid pk | |
| outreach_message_id | uuid unique fk → outreach_messages | |
| company_id | uuid fk → companies | denormalized for dispatcher filter |
| contact_id | uuid fk → contacts | |
| to_email | citext not null | snapshot at enqueue |
| mode | text check in ('manual','bulk') not null | default 'manual' (bulk is M7) |
| status | text check in ('waiting_approval','waiting_cooldown','scheduled','sending','sent','failed','cancelled','replied','followup_due','closed') | default 'scheduled'; text + CHECK, not a native enum (vocab still grows in M7/M8) |
| priority | int not null default 100 | lower = sooner |
| scheduled_for | timestamptz | when the dispatcher may send |
| cooldown_reason | text | 'company_cooldown','queue_paused','window','daily_cap','hourly_cap' |
| force_send | bool not null default false | set by `send-now`; the dispatcher skips window/cap/cooldown for the row (never global pause or suppression) |
| attempts / max_attempts | int not null | `max_attempts` snapshotted from `sending.max_attempts` at enqueue |
| gmail_thread_id / gmail_message_id | text | recorded on send |
| sent_at | timestamptz | |
| last_error | text | last Gmail / dispatch error |
| created_at / updated_at | timestamptz | `updated_at` trigger |

Added in migration `0008_m6_email_queue`.

**Indexes**
- `unique (outreach_message_id)` — one queue row per message; the idempotency guard
- `index (status, scheduled_for)` — **the dispatcher's hot path** (`due_rows_locked`)
- `index (company_id, status)` — cooldown promotion / reply-pause sweep (M8)
- `index (mode, status)`

**State transitions** — only `domains/email/service.py` writes `status` (ADR-019); every
transition appends an `email_events` row. `cooldown_reason` ∈ `{company_cooldown,
company_serialize, queue_paused, window, daily_cap, hourly_cap, reply_pause}`.

```
enqueue (POST /outreach/{id}/approve, followups, POST /email-queue:bulk-enqueue)
  → scheduled | waiting_cooldown        (company cooldown / queue_paused / a live sibling → company_serialize)
scheduled       → sending                (dispatcher: FOR UPDATE SKIP LOCKED, committed immediately)
                → waiting_cooldown        (cap / window / company cooldown re-check)
                → cancelled               (suppression re-check fails)  |  bounced → cancelled (looks_like_bounce)
sending         → sent                    (Gmail 2xx; + companies.cooldown_until bumped)
                → scheduled               (transient Gmail error, attempts < max; scheduled_for += backoff)
                → failed                   (attempts >= max, or permanent error)
failed          → scheduled               (POST /email-queue/{id}/retry; attempts reset)
waiting_cooldown → scheduled              (dispatcher: one per company, when it has no active send; reply_pause excluded)
sent            → replied                 (M8: a genuine inbound reply on this row's Gmail thread)
                → closed                  (M8: max follow-ups reached with no reply)
<non-terminal>  → waiting_cooldown(reply_pause)   (M8: a sibling for the same company got a genuine reply)
waiting_cooldown(reply_pause) → scheduled (POST /threads/{id}/resume-queue)  |  → cancelled (/cancel-queue)
any non-terminal → cancelled              (POST /email-queue/{id}/cancel)
```

### `email_events` (audit trail — append only)  — migration `0008`

| column | type | notes |
|---|---|---|
| id | uuid pk | |
| email_queue_id | uuid fk → email_queue (cascade) | |
| type | text not null | 'queued','approved','scheduled','sending','sent','send_failed','retry_scheduled','cooldown_applied','cancelled','rescheduled','suppressed','bounced','replied','closed','queue_paused_by_reply','resumed','followup_queued' |
| payload | jsonb not null default `{}` | attempt #, error, computed `retry_at`, gmail ids, followup #, intent |
| occurred_at | timestamptz not null default now() | |

**Index**: `index (email_queue_id, occurred_at)`.

---

## 5. Conversations  — migration `0009_m7_m8_threads` (M8, ADR-030)

### `threads`

| column | type | notes |
|---|---|---|
| id | uuid pk | |
| company_id | uuid fk → companies (cascade) | |
| contact_id | uuid fk → contacts (set null) | |
| gmail_thread_id | text | `unique`; the join key for inbound matching |
| subject | text | |
| status | text check in ('active','awaiting_reply','replied','closed') | default 'awaiting_reply'; text + CHECK, not a native enum |
| sentiment | text check in ('positive','interested','neutral','not_now','rejection','auto_reply','unknown') | default 'unknown'; from the latest genuine inbound |
| followups_sent | int not null default 0 | |
| max_followups | int not null default 2 | snapshot of `followups.max` at first send |
| next_followup_at | timestamptz | armed on send; `null` once `followups_sent ≥ max` / replied / closed |
| last_inbound_at / last_outbound_at | timestamptz | |
| closed_reason | text check (null or in 'replied','max_followups','manual','bounced') | |
| created_at / updated_at | timestamptz | `updated_at` trigger |

**Indexes**: `unique (gmail_thread_id)`, `index (status, next_followup_at)` — the follow-up
sweep, `index (company_id)`.

### `inbound_messages`

| column | type | notes |
|---|---|---|
| id | uuid pk | |
| thread_id | uuid fk → threads (cascade) | |
| gmail_message_id | text | `unique` — idempotent ingestion |
| from_email | citext | |
| subject / snippet / body | text | |
| received_at | timestamptz not null | Gmail `internalDate` |
| is_auto_reply | boolean not null default false | OOO detection |
| intent | text | classifier: 'positive','question','not_now','rejection','referral','auto_reply','bounce','other' |
| processed_at | timestamptz | set when `ThreadService.ingest_inbound` handled it |

**Indexes**: `unique (gmail_message_id)`, `index (thread_id, received_at)`,
`index (processed_at) where processed_at is null`.

**Reply → queue linkage.** A genuine inbound flips the thread to `replied` and, via
`domains/email`'s service, moves every non-terminal `email_queue` row for that company to
`waiting_cooldown(reply_pause)` and the originating cold row to `replied`. `reply_pause` rows are
resumed only by `POST /threads/{id}/resume-queue`.

---

## 6. Application lifecycle

> **Not yet implemented (ADR-022).** `applications` and `application_stage_history` are deferred
> to a later milestone (earliest M5) — the lifecycle has no data until outreach exists. The design
> below is unchanged and stands as the plan.

### `applications`

One row per company you are pursuing (created when a company first enters outreach).

| column | type | notes |
|---|---|---|
| id | uuid pk | |
| company_id | uuid unique fk → companies | |
| job_id | uuid fk → jobs | nullable |
| primary_contact_id | uuid fk → contacts | nullable |
| stage | application_stage enum ('discovered','researched','queued','contacted','followed_up','replied','screening','technical','hr','offer','rejected','withdrawn','closed') | default 'discovered' |
| stage_updated_at | timestamptz not null default now() | |
| outcome | text check in ('pending','offer','rejected','ghosted','withdrawn') default 'pending' | |
| next_action | text | free text reminder |
| next_action_at | timestamptz | |
| notes | text | |
| created_at / updated_at | timestamptz | |

**Indexes**: `unique (company_id)`, `index (stage)`, `index (outcome)`,
`index (next_action_at) where next_action_at is not null`.

### `application_stage_history`

Append-only `{application_id, from_stage, to_stage, changed_at, source ('system'|'user'), note}`.
Powers funnel analytics (time-in-stage, conversion rates).

---

## 7. Automation, AI, ops

### `pipeline_runs`

| column | type | notes |
|---|---|---|
| id | uuid pk | |
| kind | text not null | 'daily_discovery','research','contact_discovery','outreach_gen','send_drain','reply_scan','followups','daily_report','weekly_analytics' |
| trigger | text check in ('n8n','ui','cli','beat') not null | |
| correlation_id | text | propagated from n8n |
| status | text check in ('running','success','partial','failed','cancelled') not null default 'running' | |
| stats | jsonb not null default '{}' | includes `next: [...]` stage hints on completion |
| error | text | |
| started_at | timestamptz not null default now() | |
| finished_at | timestamptz | |

**Indexes**: `index (kind, started_at desc)`, `index (status)`.

### `stage_runs`

Sub-steps of a `pipeline_run` — one per discovery provider, named `provider:<key>`:
`{pipeline_run_id fk cascade, name, status (same check), stats jsonb, error, started_at,
finished_at}`. **Index**: `(pipeline_run_id)`.

### `llm_calls` (cost ledger + cache `[ADR-010]`)

| column | type | notes |
|---|---|---|
| id | uuid pk | |
| purpose | text not null | 'research','why_company','personalization_score','reply_classify','reply_draft','company_rerank' |
| model | text not null | |
| prompt_version | text not null | |
| cache_key | text unique not null | `sha256(prompt_version + normalized_input)` |
| company_id | uuid fk → companies `ON DELETE SET NULL` | nullable (spend history survives a company delete) |
| input_tokens / output_tokens | int | |
| cost_usd | numeric(10,4) | |
| latency_ms | int | |
| status | text check in ('ok','repaired','failed') | |
| response | jsonb | cached structured output |
| created_at | timestamptz | |

**Indexes**: `unique (cache_key)`, `index (purpose, created_at)`, `index (company_id)`.

### `settings` (runtime config — key/value)

| column | type | notes |
|---|---|---|
| key | text pk | 'sending.daily_cap','sending.window','providers.enabled','ai.monthly_budget_usd','ai.prompt_versions', 'outreach.default_mode', ... |
| value | jsonb not null | |
| updated_at | timestamptz | |
| updated_by | text | 'user','system' |

Seeded on first migration with safe defaults. The `profile` singleton below holds identity;
`settings` holds tunable behavior. A thin cache layer reads these per request.

### `profile` (singleton — enforce `id = true` boolean pk or `check (singleton)`)

| column | type | notes |
|---|---|---|
| id | boolean pk default true check (id) | single row |
| full_name / headline / summary | text | |
| portfolio_url / github_url / linkedin_url | text | |
| skills | jsonb | `[{name, level}]` |
| projects | jsonb | `[{name, blurb, url, domains[]}]` |
| target_roles | text[] | |
| target_locations | text[] | |
| exclusions | jsonb | companies/domains to never contact |
| from_email | citext | Gmail sending identity |
| sending_timezone | text | IANA tz |
| updated_at | timestamptz | |

### `notifications`  — migration `0010_m9_m10_notifications` (M9, ADR-031)

One row per (routed event, channel). Written `pending` inside the emitter's transaction; the Beat
loop `deliver_notifications` (60 s) sends it and advances the status.

| column | type | notes |
|---|---|---|
| id | uuid pk | |
| event_type | text not null | one of the 14 `app/core/events.py` constants |
| channel | text check in ('telegram','discord','email') not null | |
| title / body | text not null | rendered from the event |
| url | text | deep link back into the app |
| payload | jsonb not null default '{}' | includes `dedup` (6 h duplicate window) |
| status | text check in ('pending','sent','retrying','failed','skipped') not null default 'pending' | `skipped` = channel unconfigured at delivery |
| attempts | int not null default 0 | |
| max_attempts | int not null default 5 | from `settings.notifications.max_attempts` |
| next_attempt_at | timestamptz | exp. backoff `base·2^(n-1)`, cap 1 h |
| last_error | text | |
| sent_at | timestamptz | |
| created_at / updated_at | timestamptz | `updated_at` trigger |

**Indexes**: `(status, next_attempt_at)` (delivery scan), `(event_type, created_at)`.

### `activity_log`  — migration `0010` (M10, ADR-032)

The event bus's 2nd consumer — one row per domain event — powers the searchable operator timeline.

| column | type | notes |
|---|---|---|
| id | uuid pk | |
| type | text not null | event name |
| title / summary | text not null | |
| search | text not null default '' | lowercased `"title summary"` |
| entity_type / entity_id | text | for deep links |
| payload | jsonb not null default '{}' | |
| occurred_at | timestamptz not null default now() | |

**Indexes**: `(occurred_at DESC)`, `(type, occurred_at DESC)`, **GIN `(search gin_trgm_ops)`**
(the `pg_trgm` extension is created by this migration) for `ILIKE '%q%'` timeline search.

### `reports`  — migration `0010` (M10, ADR-032)

`{id, kind check in ('daily','weekly','monthly'), period_key, stats jsonb, rendered_md text,
created_at, updated_at}`, **unique `(kind, period_key)`**. `period_key` = `YYYY-MM-DD` (daily) |
ISO week-start date (weekly) | `YYYY-MM` (monthly). `pipelines/reporting.generate_report` upserts,
so re-running `daily-report:run` the same day mutates one row.

### `dead_letter_tasks`  — migration `0011_m11_hardening` (M11, ADR-033)

A Celery pipeline-stage task that exhausted its retries (or hit a non-retryable error) lands here
via `ResilientTask.on_failure`. Hard-deleted on requeue / discard, so the table only ever holds
**unhandled** failures.

| column | type | notes |
|---|---|---|
| id | uuid pk | |
| task_name / task_id | text | Celery task name + the failed run's task id (log correlation) |
| args / kwargs | jsonb | the original call — replayed verbatim on requeue |
| error | text | `Type: message` (≤ 4000) |
| traceback | text | ≤ 16000; **treat as sensitive** — owner-only, retention-swept (`docs/SECURITY.md`) |
| retries | int | attempts made before giving up |
| status | text check in ('pending','requeued','discarded') default 'pending' | |
| correlation_id | text | |
| created_at / handled_at | timestamptz | |

**Index**: `(status, created_at)`.

### `idempotency_keys`  — migration `0011` (M11, ADR-033)

Replay cache for `POST /pipeline/stages/*:run`. `id = sha256(key + "\n" + method + "\n" + path)`
so a value is scoped to one route. Written in the same transaction that creates the `pipeline_runs`
row; swept by the retention job (`retention.idempotency_key_hours`, default 48).

`{id text pk, request_key text, method text, path text, status_code int, response_body jsonb,
created_at}`. **Index**: `(created_at)`.

### `oauth_tokens`

Encrypted Gmail (and future) OAuth tokens: `{provider pk, access_token, refresh_token, scope,
email_address, expires_at, updated_at}`. `access_token` / `refresh_token` are **Fernet
ciphertext** (`core/crypto`, `TOKEN_ENCRYPTION_KEY`) — written encrypted, decrypted only in the
dispatcher / refresh path. `email_address` (added in `0008`) is the connected sending account,
validated against `GMAIL_SENDING_DOMAIN`. Single-user, so one row per provider (`google`).

### `gmail_sync_state`

`{id=true singleton, history_id text, watch_expiration timestamptz, last_full_sync_at}`.

---

## 8. Index strategy summary

| Query pattern | Supporting index |
|---|---|
| Dispatcher: "due, sendable queue rows" | `email_queue (status, scheduled_for)` |
| Reply pause: "this company's live queue rows" | `email_queue (company_id, status)` |
| Follow-up sweep | `threads (status, next_followup_at)` |
| Discovery dedup by domain | `companies unique(domain) partial` |
| Discovery dedup by fuzzy name | `companies gin (name gin_trgm_ops)` |
| Source re-observation upsert | `company_sources unique(source_key, external_id)` |
| Idempotent inbound ingestion | `inbound_messages unique(gmail_message_id)` |
| LLM cache hit | `llm_calls unique(cache_key)` |
| Dashboard funnel counts | `applications (stage)`, `contacts (company_id, role_category)` |
| "Companies using tech X" | `company_research gin (technical jsonb_path_ops)` |

---

## 9. Design decisions & trade-offs

1. **No `user_id` anywhere** `[ADR-001]`. Personal system. A future multi-user migration adds
   `user_id` + RLS in one pass; documented rather than pre-built.
2. **Content vs delivery split** (`outreach_messages` ⟂ `email_queue`). Separation of concerns:
   regenerating content, editing, and scoring never touch delivery state; the state machine stays
   small and auditable.
3. **State machine in application code, not DB triggers.** Transitions must emit events, write
   `email_events`, and be unit-testable. Triggers are invisible and hard to test.
4. **`jsonb` for AI payloads, promoted columns for filters.** Balances prompt-evolution freedom
   against query performance.
5. **Append-only history tables** (`*_versions`, `email_events`, `application_stage_history`,
   `llm_calls`). An autonomous outreach system needs a defensible record of what it did and why.
6. **Soft delete only where it prevents rework.** `companies`/`contacts` get `deleted_at` so a
   deleted company is not re-imported next night; transactional tables hard-delete.
7. **`settings` table over env for behavior knobs.** Caps, weights, enabled providers, and prompt
   versions change often and must be editable from the UI without a redeploy. Secrets stay in env.
8. **Native enums for stable sets, `text + check` for evolving ones.** Adding an enum value needs a
   migration; `intent`/`sentiment` vocab will churn, so those are `text`.
9. **`suppression_list` checked twice** — at enqueue and at send — because time passes between
   them and a bounce/opt-out can land in the gap.
10. **Denormalized `cooldown_until` / `queue_paused` on `companies`** so the dispatcher's filter is
    a single indexed scan, not a per-row join to the queue.

---

## 10. Migration & seeding

- Alembic, one migration per logical change; `alembic upgrade head` in the release step.
- Every migration must be reversible or explicitly marked irreversible with a comment.

**History**

| Revision | Contents |
|---|---|
| `0001_baseline` | extensions (`pgcrypto`, `pg_trgm`, `citext`, `unaccent`); `profile`, `settings`, `oauth_tokens`, `gmail_sync_state`; `set_updated_at()` trigger |
| `0002_seed_defaults` | empty `profile` singleton; `settings` defaults (send caps, `default_mode=manual`, enabled providers, AI budget) |
| `0003_m1_core_entities` | enums `company_priority` / `company_status` / `role_category` / `email_status`; `immutable_unaccent()` helper; `companies`, `company_sources`, `contacts`, `jobs`, `suppression_list` with all indexes; `updated_at` triggers |
| `0004_pipeline_runs` | `pipeline_runs` + `stage_runs` (execution tracking); status/trigger as text + CHECK |
| `0005_m3_research` | `llm_calls` (cost ledger + `unique(cache_key)` response cache), `company_research` (`unique(company_id)`, `gin(technical jsonb_path_ops)`), `company_research_versions` (append-only, `+ superseded_at`); idempotent seed of new `ai.*` settings |
| `0006_m4_contacts_enrichment` | `contacts` gains `email_candidates` / `provenance` / `discovery_source` / `review_status` / `discovery_score` (+ `review_status` / `deleted_at` indexes); idempotent seed of `contacts.*` settings |
| `0007_m5_outreach` | `resumes`, `outreach_messages` (text + CHECK vocab; partial-unique "one active per target+type"; `updated_at` triggers); idempotent seed of `outreach.*` settings + merge of the outreach purposes into `ai.model_routing` / `ai.model_fallback` |
| `0008_m6_email_queue` | `email_queue` (text + CHECK vocab; `unique(outreach_message_id)`; `(status, scheduled_for)` dispatcher index; `updated_at` trigger), `email_events` (append-only), `oauth_tokens.email_address`; idempotent seed of `sending.max_attempts` / `sending.retry_base_seconds` |
| `0009_m7_m8_threads` | `threads` + `inbound_messages` (text + CHECK vocab; `(status, next_followup_at)` follow-up-sweep index; unprocessed-inbound partial index; `updated_at` trigger); idempotent seed of `sending.mode_overrides` / `sending.bounce_rate_*` (M7) + `followups.close_grace_days` / `replies.*` (M8) — no schema change for M7 |
| `0010_m9_m10_notifications` | `notifications` (text + CHECK vocab; `(status, next_attempt_at)` delivery-scan index; `updated_at` trigger), `activity_log` (`(occurred_at DESC)`, `(type, occurred_at DESC)`, **GIN `(search gin_trgm_ops)`**), `reports` (unique `(kind, period_key)`; `updated_at` trigger); idempotent seed of `notifications.enabled` / `notifications.default_channels` / `notifications.max_attempts` / `notifications.retry_base_seconds` |
| `0011_m11_hardening` | `dead_letter_tasks` (`(status, created_at)` index), `idempotency_keys` (text pk, `(created_at)` index); widen `ck_suppression_list_reason` to allow `'retention'`; idempotent seed of the seven `retention.*` settings |

Not yet created: `applications` — added by its milestone.
