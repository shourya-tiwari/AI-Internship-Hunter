# API_SPEC.md

REST API for **AI Internship Hunter**. Planned surface — endpoints are added milestone by
milestone (see [`ROADMAP.md`](./ROADMAP.md)). Base path: **`/api/v1`**.

---

## 1. Conventions

- **Transport**: JSON over HTTPS. `Content-Type: application/json` unless noted (resume upload is
  `multipart/form-data`).
- **Versioning**: URL-prefixed (`/api/v1`). Breaking changes → `/api/v2`.
- **Timestamps**: ISO-8601 UTC (`2026-09-06T09:00:00Z`).
- **IDs**: UUID strings.
- **Naming**: snake_case fields, kebab-case multi-word path segments, plural collections.
- **Actions** that are not plain CRUD use a `POST .../{id}/{verb}` or `POST /resource:{verb}`
  form (e.g. `POST /email-queue/{id}/send-now`, `POST /pipeline/stages/discovery:run`).

### Pagination (list endpoints)

Query: `?page=1&page_size=25&sort=-created_at&<filters>`. Response:

```json
{
  "data": [ /* items */ ],
  "meta": { "page": 1, "page_size": 25, "total": 342, "total_pages": 14 }
}
```

`page_size` max 100. Cursor pagination (`?cursor=`) added later for large exports.

### Single resource

```json
{ "data": { /* resource */ } }
```

---

## 2. Authentication

| Caller | Mechanism |
|---|---|
| **Web UI** (single user) | Supabase Auth. UI obtains a JWT; sends `Authorization: Bearer <jwt>`. Backend verifies signature + audience against Supabase JWKS. |
| **n8n → backend** | Static **service token**: `Authorization: Bearer <SERVICE_TOKEN>`. Scope limited to `/pipeline/*` and `/webhooks/*`. Rotatable via env. |
| **Gmail Pub/Sub → `/webhooks/gmail`** | Google-signed OIDC JWT (`Authorization: Bearer`) verified against Google certs + expected audience, **plus** a shared `?token=` secret. |
| **Local CLI** | No HTTP — calls the service layer directly. |

No public/unauthenticated endpoints except `GET /health`.

`GET /api/v1/me` → `{ data: { email, role: "owner", profile_complete: bool } }`.

### Scopes

`owner` (UI, full access) · `service` (n8n, pipeline+webhooks only). Enforced by a FastAPI
dependency per router.

---

## 3. Error handling

RFC 9457 `application/problem+json`:

```json
{
  "type": "https://errors.aih.local/validation",
  "title": "Validation failed",
  "status": 422,
  "detail": "1 field is invalid",
  "instance": "/api/v1/outreach/generate",
  "errors": [
    { "field": "contact_id", "code": "not_found", "message": "No contact with that id" }
  ],
  "correlation_id": "01J9Z..."
}
```

| HTTP | `type` slug | When |
|---|---|---|
| 400 | `bad_request` | malformed body / query |
| 401 | `unauthorized` | missing/invalid token |
| 403 | `forbidden` | wrong scope |
| 404 | `not_found` | unknown id |
| 409 | `conflict` | state-machine violation (e.g. approve an already-sent item), duplicate |
| 422 | `validation` | schema valid but semantically wrong |
| 429 | `rate_limited` | throttle; includes `Retry-After` |
| 502 | `upstream_error` | Gmail / LLM / provider failure (non-retryable surfaced) |
| 503 | `dependency_unavailable` | DB / Redis / Gmail token down |

Every response carries `X-Correlation-Id` (propagated from n8n's `correlation_id` when present).

### Idempotency

`POST /outreach/generate`, `POST /outreach/{id}/regenerate`, `POST /email-queue/{id}/send-now`,
and all `/pipeline/stages/*:run` accept `Idempotency-Key: <uuid>`. Repeated key within 24h returns
the original result (200) instead of acting again.

### Rate limiting

Per-token sliding window (default 120 req/min UI, 30 req/min service). Mutations to sending
endpoints additionally checked against `settings` safety caps at the service layer.

---

## 4. Endpoints

Legend: 🔒 owner · ⚙️ service · 🌐 webhook

### 4.1 Health & meta

| Method | Path | Notes |
|---|---|---|
| GET | `/health` | liveness, no auth |
| GET | `/health/ready` | 🔒 DB + Redis + Gmail token readiness |
| GET | `/me` | 🔒 current user + profile status |

### 4.2 Companies

Status legend: **[M1]** implemented · **[M3+]** planned.

| Method | Path | Notes |
|---|---|---|
| GET | `/companies` | 🔒 **[M1]** filters: `status`, `priority`, `ai_domain`, `hiring_status`, `has_internships`, `in_cooldown`, `created_after`, `q` (name / domain); `sort` (`name`, `-created_at`, `-discovery_score`, …); `page`, `page_size` |
| POST | `/companies` | 🔒 **[M1]** manual add (see body below). Runs dedup → `409` + `existing_id` on a match. `source_key` defaults to `"manual"` and a `company_sources` row is written. |
| GET | `/companies/{id}` | 🔒 **[M1]** full record + `counts` `{jobs, internships, contacts, contacts_with_email}` |
| PATCH | `/companies/{id}` | 🔒 **[M1]** any writable field (unknown keys → `422`); `{ priority?, status?, notes?, cooldown_until?, queue_paused?, ai_domains?, … }` |
| DELETE | `/companies/{id}` | 🔒 **[M1]** soft delete; `?suppress=true` also blocks the domain |
| GET | `/companies/{id}/jobs` | 🔒 **[M1]** (served by the jobs router) |
| GET | `/companies/{id}/contacts` | 🔒 **[M1]** (served by the contacts router) |
| GET | `/companies/{id}/research` | 🔒 **[M3]** current research record; `?history=true` → version list; `404` if none |
| POST | `/companies/{id}/research` | 🔒/⚙️ **[M3]** trigger (re)research → `202` + `run_id` (scoped `research` run); `409` if fresh unless `?force=true` |
| POST | `/companies/{id}/contacts:discover` | 🔒/⚙️ **[M4]** run contact discovery for this company |
| GET | `/companies/{id}/threads` | 🔒 **[M8]** conversations |

**`POST /companies` body** (all optional except `name`): `name`, `website`, `careers_url`,
`linkedin_url`, `domain` (overrides the domain derived from `website`), `location`, `hq_country`
(ISO-2), `size_bucket`, `funding_stage`, `ai_domains[]` (controlled vocab), `hiring_status`,
`has_internships`, `priority`, `status`, `notes`, `source_key`.

**Company (read) shape** (M1)

```json
{
  "id": "…", "name": "Acme AI", "slug": "acme-ai", "domain": "acme.ai",
  "website": "https://acme.ai", "careers_url": null, "linkedin_url": null,
  "location": "Bangalore, IN", "hq_country": "IN", "size_bucket": "11-50",
  "funding_stage": "seed", "ai_domains": ["llm", "rag"], "hiring_status": "actively-hiring",
  "has_internships": true, "discovery_score": null, "priority": "high", "status": "researched",
  "cooldown_until": null, "queue_paused": false, "first_source_key": "manual", "notes": null,
  "counts": { "jobs": 3, "internships": 1, "contacts": 4, "contacts_with_email": 2 },
  "created_at": "2026-09-01T09:03:00Z", "updated_at": "2026-09-05T09:10:00Z"
}
```

**Duplicate on create** → `409`:

```json
{ "type": "https://errors.aih.local/conflict", "title": "Conflicting request", "status": 409,
  "detail": "a company matching 'Acme AI' already exists",
  "existing_id": "…", "resource": "company", "instance": "/api/v1/companies" }
```

### 4.3 Jobs

| Method | Path | Notes |
|---|---|---|
| GET | `/jobs` | 🔒 **[M1]** filters: `company_id`, `is_internship`, `is_early_career`, `status`, `employment_type`, `posted_after`, `q` (title); `sort` (`title`, `-posted_at`, `-discovered_at`, …); paginate |
| POST | `/jobs` | 🔒 **[M1]** `{ company_id, title, url, location?, employment_type?, is_remote?, is_internship?, is_early_career?, description?, posted_at?, status?, ats_provider?, ats_job_id? }`. Dedup on `url` and `(ats_provider, ats_job_id)` → `409` + `existing_id`. `is_internship`/`is_early_career` are classified from the title+description when omitted. |
| GET | `/jobs/{id}` | 🔒 **[M1]** |
| PATCH | `/jobs/{id}` | 🔒 **[M1]** any writable field |
| DELETE | `/jobs/{id}` | 🔒 **[M1]** hard delete |

### 4.4 Contacts

| Method | Path | Notes |
|---|---|---|
| GET | `/contacts` | 🔒 **[M1]** filters: `company_id`, `role_category`, `email_status`, `is_decision_maker`, `has_email`, `q` (name); `sort` (`full_name`, `-created_at`, …); paginate |
| POST | `/contacts` | 🔒 **[M1]** `{ company_id, full_name, role_title?, role_category?, seniority?, linkedin_url?, github_url?, email?, email_status?, notes? }`. `role_category` + `seniority` + `is_decision_maker` are classified from `role_title` when omitted. Unknown `company_id` → `422`; duplicate (LinkedIn / email / same name at company) → `409` + `existing_id`. |
| GET | `/contacts/{id}` | 🔒 **[M1]** |
| PATCH | `/contacts/{id}` | 🔒 **[M1]** any writable field; changing `role_category` recomputes `is_decision_maker` |
| DELETE | `/contacts/{id}` | 🔒 **[M1]** hard erasure (GDPR); `?suppress=true` also blocks the email; `204` |
| POST | `/contacts/{id}/verify-email` | 🔒 **[M4]** run verification adapter, update `email_status` |

### 4.5 Outreach messages (content)

| Method | Path | Notes |
|---|---|---|
| GET | `/outreach` | 🔒 **[M5]** filters: `company_id`, `contact_id`, `type`, `status`, `needs_review`, `min_score`, `max_score`; paginate |
| GET | `/outreach/{id}` | 🔒 **[M5]** full body + `score_breakdown` + `generations` history + `parent_message_id` lineage |
| PATCH | `/outreach/{id}` | 🔒 **[M5]** `{ subject?, body?, resume_id? }` sets `edited_by_user=true` (empty body → `422`; unknown `resume_id` → `422`; non-draft/approved → `409`) |
| POST | `/outreach/{id}/regenerate` | 🔒 **[M5]** `{ instructions? }` — **synchronous**: supersedes the current draft and returns a fresh, re-scored one |
| POST | `/outreach/{id}/approve` | 🔒 **[M6]** message → `approved` **and enqueues** — returns `{ message, queue }` where `queue` is the new `email_queue` row (`scheduled`, or `waiting_cooldown`) or `null` for a `linkedin_request`. `409` if the contact has no verified email / is suppressed / is already queued. |
| POST | `/outreach/{id}/reject` | 🔒 **[M5]** `{ reason? }` → message `rejected` (sent/superseded → `409`) |

Batch generation is a pipeline stage, not a per-message endpoint:
`POST /pipeline/stages/outreach-gen:run` (§4.11) generates the cold email + LinkedIn request
+ 2 follow-ups for every `ready` company that has a verified engineering decision-maker.

**Message response**

```json
{
  "data": {
    "id": "…", "type": "cold_email", "channel": "email",
    "subject": "Internship — RAG eval tooling at Acme AI",
    "body": "Hi Priya, …",
    "resume_id": "…", "resume_key": "llm",
    "personalization_score": 91,
    "needs_review": false,
    "score_breakdown": {
      "checks": [
        { "label": "mentions_product", "passed": true },
        { "label": "mentions_ai_domain", "passed": true },
        { "label": "mentions_recipient_role", "passed": true },
        { "label": "references_specific_fact", "passed": true },
        { "label": "specific_contribution", "passed": false }
      ],
      "notes": "Could name a concrete first project."
    },
    "generations": [ { "attempt": 1, "trigger": "generate", "score": 91, "checks": [ … ] } ],
    "parent_message_id": null,
    "model": "…", "prompt_version": "outreach_cold_v1", "status": "draft"
  }
}
```

### 4.6 Email queue (delivery)

Enqueue is done by `POST /outreach/{id}/approve` (§4.5, M6) — approval creates the queue row
directly in `scheduled` (or `waiting_cooldown` if the company is cooling down). Sending is done
by the Celery Beat dispatcher (`drain_email_queue`, every 2 min); these endpoints only manage the
rows. Every state change appends an `email_events` row.

| Method | Path | Notes |
|---|---|---|
| GET | `/email-queue` | 🔒 **[M6]** filters: `status`, `mode`, `company_id`, `scheduled_before`, `scheduled_after`; `sort` (`-created_at`, `scheduled_for`, `priority`, `sent_at`); paginate |
| GET | `/email-queue/status` | 🔒 **[M6]** `{ global_paused, sent_today, daily_cap, effective_daily_cap (warmup), sent_this_hour, hourly_cap, window, within_window, next_send_at, gmail_connected, counts_by_status }` |
| POST | `/email-queue:pause` | 🔒 **[M6] global emergency stop** — sets `settings.sending.global_paused=true`; the dispatcher sends nothing (even `send-now` rows) |
| POST | `/email-queue:resume` | 🔒 **[M6]** clears the pause and nudges the dispatcher |
| POST | `/email-queue:bulk-enqueue` | 🔒/⚙️ **[M7]** `{ company_ids?, dry_run? }` — Bulk Automation: enqueue every `approved` email draft with no live queue row, spreading `scheduled_for` (random gaps, caps, one active send per company). `dry_run` returns `{ selected, scheduled, deferred, preview[] }` without writing. |
| POST | `/email-queue/reorder` | 🔒 **[M7]** `{ ordered_ids }` → assign ascending priorities (10, 20, …) |
| GET | `/email-queue/{id}` | 🔒 **[M6]** the row + `events[]` (full audit trail) + `message` snapshot (subject/body/resume_key/score) |
| POST | `/email-queue/{id}/approve` | 🔒 **[M6]** `waiting_approval → scheduled`; `200` no-op if already `scheduled`, `409` otherwise |
| POST | `/email-queue/{id}/send-now` | 🔒 **[M6]** `force_send=true`, `scheduled_for=now` → dispatcher skips window/caps/cooldown for this row. `409` if `sending`/`sent`/`cancelled`. Still honours **global pause + suppression**. |
| POST | `/email-queue/{id}/retry` | 🔒 **[M6]** `failed → scheduled` (attempts reset); `409` if not `failed` |
| POST | `/email-queue/{id}/cancel` | 🔒 **[M6]** `{ reason? }` → `cancelled` (any non-terminal state); also rejects the outreach message |
| PATCH | `/email-queue/{id}` | 🔒 **[M6]** `{ scheduled_for?, priority? }` reschedule / reprioritise (`scheduled` / `waiting_cooldown` / `failed`) |

**Gmail connect** (§4.10): `GET /gmail/status`, `GET /gmail/oauth-url`, `POST /gmail/connect`
`{ code, state? }`, `POST /gmail/disconnect`. The Google redirect URI is a frontend page
(`/settings/gmail/callback`) that POSTs the code to `/gmail/connect` under the owner session, so
the token exchange is always authenticated.

### 4.7 Threads & replies

Threads are created by the dispatcher on send; inbound is ingested by
`POST /pipeline/stages/reply-scan:run` (§4.11, polling — no webhook in M8). A genuine reply
pauses the company's queue automatically; follow-ups are scheduled by `followups:run`.

| Method | Path | Notes |
|---|---|---|
| GET | `/threads` | 🔒 **[M8]** filters: `status`, `sentiment`, `company_id`, `followup_due_before`; `sort` (`-updated_at`, `next_followup_at`, …); paginate |
| GET | `/threads/{id}` | 🔒 **[M8]** the thread + `timeline[]` (outbound queue rows + inbound messages, interleaved by time) + `reply_draft_id` |
| PATCH | `/threads/{id}` | 🔒 **[M8]** `{ status?, sentiment?, max_followups?, next_followup_at? }` |
| POST | `/threads/{id}/draft-reply` | 🔒 **[M8]** generate a contextual reply draft (LLM) → `outreach_messages` type `reply_draft`, `status='draft'` (manual send only) |
| POST | `/threads/{id}/resume-queue` | 🔒 **[M8]** move that company's `waiting_cooldown(reply_pause)` rows back to `scheduled`; returns `{ thread, affected }` |
| POST | `/threads/{id}/cancel-queue` | 🔒 **[M8]** cancel that company's remaining non-terminal queue rows |

### 4.8 Applications (pipeline board) — **deferred (ADR-022)**

Not built in M1. The `applications` table and these endpoints land in a later milestone
(earliest M5) once outreach produces data to track.

| Method | Path | Notes |
|---|---|---|
| GET | `/applications` | 🔒 filters: `stage`, `outcome`, `next_action_before`. Supports `?group_by=stage` for board view |
| GET | `/applications/{id}` | 🔒 stage history, linked company/job/contact, threads |
| PATCH | `/applications/{id}` | 🔒 `{ stage?, outcome?, next_action?, next_action_at?, notes? }` — writes `application_stage_history` |

### 4.9 Dashboard & analytics  — **[M10, ADR-032]**

All read-only. Every dashboard number is a live `COUNT`/`date_trunc` over the domain tables, so it
reconciles with the raw data by construction.

| Method | Path | Notes |
|---|---|---|
| GET | `/dashboard/summary` | 🔒 headline counts (`pipeline`, `companies`, `contacts`, `jobs`, `outreach`, `emails`, `replies`, `interviews`), `rates`, `sending`, `notifications` |
| GET | `/analytics/funnel` | 🔒 9 ordered stages `[{ stage, count, conversion_from_prev }]` (discovered→researched→contacts_found→verified_email→outreach_generated→queued→sent→replied→positive) |
| GET | `/analytics/activity` | 🔒 `?granularity=day\|week\|month&buckets=30` → `date_trunc` series for companies / contacts / research / outreach / emails_sent / replies |
| GET | `/analytics/timeline` | 🔒 searchable activity log — `?q=` (ILIKE on title+summary, pg_trgm), `?type=` (repeatable), `?cursor=` (base64), `?limit=` → `{ data[], next_cursor }` |
| GET | `/analytics/discovery` | 🔒 `{ by_source, by_priority, with_internships }` |
| GET | `/analytics/research` | 🔒 `{ companies_researched, total_cost_usd, avg_confidence }` |
| GET | `/analytics/queue` | 🔒 `{ by_status, by_mode, waiting_cooldown_by_reason }` |
| GET | `/analytics/gmail` | 🔒 `{ by_event, last_sent_at }` from `email_events` |
| GET | `/analytics/events` | 🔒 the 14 domain-event type names (for the timeline type filter) |
| GET | `/analytics/export` | 🔒 `?dataset=` streaming `text/csv`; one of `companies`, `contacts`, `jobs`, `outreach`, `email_queue`, `email_events`, `notifications`, `activity`; unknown → `422` |
| GET | `/reports/{kind}` | 🔒 `kind` ∈ `daily\|weekly\|monthly`; optional `?date=` / `?week=` / `?month=` → `{ id, kind, period_key, stats, rendered_md, … }`; `404` if not yet generated |
| GET | `/analytics/ai-spend` | 🔒 **[M3]** `{ month, budget_usd, spent_usd, remaining_usd, exceeded, calls, by_purpose[], by_day[] }` — current UTC month, non-`failed` `llm_calls` only |
| GET | `/analytics/outreach` | 🔒 **[M8]** `?days=30` → `{ sent, delivered, bounced, replies, threads_replied, followups_sent, reply_rate, bounce_rate, follow_up_rate, by_day[] }` |

Reports are generated by the `daily-report:run` pipeline stage (§4.11) — idempotent on
`(kind, period_key)`; `params.kinds` selects `["daily"]` (default), `["weekly"]`, `["monthly"]`.

**`/dashboard/summary` shape**

```json
{
  "data": {
    "pipeline":   { "runs_7d": { "daily_discovery": 7 }, "failed_7d": 0, "last_run": { "kind": "followups", "status": "success", "at": "…" } },
    "companies":  { "total": 210, "discovered": 90, "researched": 60, "ready": 12, "in_outreach": 40, "engaged": 8 },
    "contacts":   { "total": 380, "decision_makers": 210, "verified_emails": 190 },
    "outreach":   { "generated": 120, "drafts": 12, "approved": 5, "sent": 103 },
    "emails":     { "awaiting_approval": 5, "queued": 18, "sending": 0, "sent": 220, "failed": 3, "replied": 24, "bounced": 7 },
    "replies":    { "total": 24, "positive": 6, "threads_replied": 22 },
    "interviews": { "total": 6 },
    "rates":      { "positive_reply_rate": 0.027, "reply_rate": 0.109, "bounce_rate": 0.031 },
    "sending":    { "global_paused": false, "sent_today": 14, "sent_this_hour": 2, "daily_cap": 30, "hourly_cap": 5, "within_window": true, "next_send_at": "…" },
    "notifications": { "pending": 1, "sent": 40, "failed": 2 }
  }
}
```

### 4.10 Profile, settings, resumes

| Method | Path | Notes |
|---|---|---|
| GET | `/profile` | 🔒 |
| PUT | `/profile` | 🔒 full replace of candidate profile |
| GET | `/settings` | 🔒 all runtime knobs (grouped) |
| PATCH | `/settings` | 🔒 `{ "sending.daily_cap": 40, "outreach.default_mode": "manual", ... }` partial update, validated per key |
| GET | `/resumes` | 🔒 **[M5]** all uploaded resumes, ordered by `key` |
| POST | `/resumes` | 🔒 **[M5]** `multipart`: `file` (≤5 MB), `key` (one of `llm/robotics/cv/nlp/backend/ml-infra/general`), `label`, `tags` (comma-separated), `is_default?`. Unknown `key` → `422`; duplicate `key` → `409` |
| DELETE | `/resumes/{id}` | 🔒 **[M5]** `409` if attached to a `draft`/`approved` outreach message; else deletes the row + blob |
| GET | `/gmail/status` | 🔒/⚙️ **[M6]** `{ connected, email_address, scope, expires_at, sending_domain_ok }` |
| GET | `/gmail/oauth-url` | 🔒 **[M6]** `{ authorization_url, state }` — start the consent flow |
| POST | `/gmail/connect` | 🔒 **[M6]** `{ code, state? }` → exchange, encrypt (Fernet), store; `409` if the account is not on `GMAIL_SENDING_DOMAIN` |
| POST | `/gmail/disconnect` | 🔒 **[M6]** drops the stored token |

**Key settings groups**: `sending` (`default_mode`, `daily_cap`, `hourly_cap`,
`per_company_cooldown_days`, `window` `{start,end,timezone}`, `min_gap_seconds`,
`max_gap_seconds`, `warmup`, `global_paused`, `max_attempts`, `retry_base_seconds`),
`followups` (`enabled`, `max`, `gap_days_1`, `gap_days_2`), `providers` (`enabled[]`,
per-provider config), `contacts` (people/enrichment providers, verification mode), `ai`
(`monthly_budget_usd`, `prompt_versions`, `personalization_threshold`, `model_routing`),
`outreach` (`enabled_types`, `batch_limit`), `scoring`, `notifications`.

### 4.11 Pipeline control (⚙️ n8n + 🔒 UI)

| Method | Path | Notes |
|---|---|---|
| POST | `/pipeline/stages/discovery:run` | ⚙️/🔒 **[M2]** start discovery. Body `{ correlation_id?, params? }` where `params.providers` is an optional list of provider keys. Returns `202` + `{ run_id, kind, status: "running" }` and enqueues a Celery task. `Idempotency-Key` accepted, not yet enforced. |
| GET | `/pipeline/runs` | 🔒 **[M2]** filters: `kind`, `status`, `started_after`; `sort` (`-started_at`); paginate |
| GET | `/pipeline/runs/{run_id}` | ⚙️/🔒 **[M2]** poll target for n8n — full run + `stage_runs` + `stats.next` |
| POST | `/pipeline/runs/{run_id}/cancel` | 🔒 **[M2]** cooperative cancel (the run stops at the next provider boundary) |
| GET | `/pipeline/providers` | 🔒 **[M2]** every registered provider + enabled / configured state + config + last run |
| PATCH | `/pipeline/providers/{key}` | 🔒 **[M2]** `{ enabled?, config? }` → updates `settings["providers.*"]` |
| POST | `/pipeline/stages/research:run` | ⚙️/🔒 **[M3]** start research. Body `params` accepts `company_ids?` (list; default = new/stale) and `force?`. `202` + `{ run_id, kind: "research", status }`. Stats: `{ companies_selected, researched, cached, failed, cost_usd, month_to_date_usd, budget_remaining_usd, halted? }`. |
| POST | `/pipeline/stages/contact-discovery:run` | ⚙️/🔒 **[M4]** `params.company_ids?` (default = `researched`/`contact_pending`), `force?`. Stats: `{ companies_selected, candidates_found, contacts_new, emails_verified, review_required }`. |
| POST | `/pipeline/stages/outreach-gen:run` | ⚙️/🔒 **[M5]** `params.company_ids?` (default = `ready`), `force?`. Generates cold email + LinkedIn request + 2 follow-ups per `ready` company with a verified engineering decision-maker; regenerates a sub-threshold draft once. Stats: `{ companies_selected, messages_generated, needs_review, cost_usd, month_to_date_usd, budget_remaining_usd, halted? }`. |
| POST | `/pipeline/stages/reply-scan:run` | ⚙️/🔒 **[M8]** poll Gmail for inbound replies (from `gmail_sync_state.history_id`, fallback `messages.list`). Idempotent + resumable. Stats: `{ messages_scanned, genuine_replies, auto_replies, bounces, already_seen, queue_rows_paused, draft_worthy }`. |
| POST | `/pipeline/stages/followups:run` | ⚙️/🔒 **[M8]** draft replies for `replied` threads, enqueue due follow-ups, close exhausted threads. Stats: `{ reply_drafts, followups_queued, threads_closed }`. |
| POST | `/pipeline/stages/daily-report:run` | ⚙️/🔒 **[M10]** generate the summary report(s). `params.kinds?` ∈ `[["daily"] (default), ["weekly"], ["monthly"]]`. Idempotent on `(kind, period_key)`. Stats: `{ generated: ["daily:2026-09-10"] }`. |
| POST | `/pipeline/stages/retention:run` | ⚙️/🔒 **[M11]** purge stale `activity_log` / `llm_calls` / `pipeline_runs` / `notifications` / `idempotency_keys`, null old `raw_payload`, and hard-delete + suppress unengaged contacts. `params.dry_run?` (bool) reports counts without writing. Windows from `settings.retention.*` (floored). Stats: per-table counts. |

Future stages add their own explicit `POST /pipeline/stages/<stage>:run` route in the milestone
that builds them; an unknown stage is `404`.

**Idempotency (M11).** Every `POST /pipeline/stages/*:run` honours an optional `Idempotency-Key`
header: a repeat of the same key on the same route replays the original `202` body without
re-triggering the work (the key is stored in the run's transaction, scoped to `(key, method,
path)`, and swept after `settings.retention.idempotency_key_hours`). n8n sets one per logical run.

**Run shape** (n8n polls `GET /pipeline/runs/{id}`)

```json
{
  "data": {
    "id": "…", "kind": "daily_discovery", "trigger": "n8n",
    "correlation_id": "wf-exec-123", "status": "partial", "error": null,
    "stats": { "providers_ok": 6, "providers_failed": 1, "companies_found": 140,
               "companies_new": 9, "companies_updated": 122, "jobs_new": 22,
               "skipped_dupe": 96, "next": ["research"] },
    "stage_runs": [
      { "id": "…", "name": "provider:greenhouse", "status": "success",
        "stats": { "companies": 12, "companies_new": 3, "jobs_new": 8 }, "error": null,
        "started_at": "…", "finished_at": "…" },
      { "id": "…", "name": "provider:vc_portfolio", "status": "failed",
        "stats": {}, "error": "PoliteClientError: request to … failed after 4 attempts",
        "started_at": "…", "finished_at": "…" }
    ],
    "started_at": "2026-09-06T09:00:03Z", "finished_at": "2026-09-06T09:04:11Z"
  }
}
```

### 4.12 Webhooks (🌐)

| Method | Path | Notes |
|---|---|---|
| POST | `/webhooks/gmail` | Gmail Pub/Sub push. Verifies Google JWT + shared secret. Enqueues history sync. Always `200` quickly. |
| POST | `/webhooks/n8n/{event}` | Optional callback channel for n8n (e.g. `approval-decision`). Service token. |

### 4.13 Notifications  — **[M9, ADR-031]**

| Method | Path | Notes |
|---|---|---|
| GET | `/notifications` | 🔒 recent, filter `status`, `event_type`, `channel`; `sort` (`-created_at`), paginate |
| POST | `/notifications:test` | 🔒 `{ channel }` (`telegram\|discord\|email`) → `{ channel, delivered, error }` — builds the live adapter and sends immediately |
| GET | `/notifications/{id}` | 🔒 one row |
| POST | `/notifications/{id}/retry` | 🔒 re-queue a `failed`/`skipped` row (`→ pending`, `next_attempt_at = now`) — the Beat loop picks it up |
| POST | `/notifications/{id}/resend` | 🔒 clone the row (even a `sent` one) as a fresh `pending` row with a new `dedup` |

Routing is configured under `settings["notifications.routes"]` — a per-event → `[channel]` matrix.
An event with no explicit route falls back to `notifications.default_channels` iff it is a
high-signal event (`positive_reply`, `question_reply`, `referral_reply`, `interview_scheduled`,
`queue_paused_by_reply`, `sending_auto_paused`, `pipeline_failed`, `work_email_found`).
`notifications.enabled = false` mutes everything. n8n keeps only its own workflow-health alerts.

### 4.14 Ops / admin  — **[M11, ADR-033/034]**

| Method | Path | Notes |
|---|---|---|
| GET | `/admin/dead-letters` | 🔒 `?status=pending\|requeued\|discarded`, `?limit` — exhausted Celery tasks (task + args + error + traceback) |
| GET | `/admin/dead-letters/{id}` | 🔒 one row |
| POST | `/admin/dead-letters/{id}/requeue` | 🔒 re-dispatch the original task with its stored args (allow-listed task names only), then hard-delete the row → `{ requeued: "<task>" }` |
| DELETE | `/admin/dead-letters/{id}` | 🔒 discard (hard delete), `204` |
| GET | `/admin/diagnostics` | 🔒/⚙️ JSON operational snapshot: queue depth, send rate, AI spend MTD, notification/pipeline failures, dead-letter depth, circuit-breaker state, running `version` |
| GET | `/metrics` | 🔒/⚙️ Prometheus text exposition (`text/plain; version=0.0.4`) of the same gauges |
| GET | `/gdpr/export` | 🔒 `?email=` → everything the system holds about that address (contacts, outreach, threads, suppression) — a Subject Access Request |
| POST | `/gdpr/erase` | 🔒 `{ email }` → hard-delete every matching contact + add a suppression entry → `{ email, contacts_deleted, suppressed }` |

`DELETE /contacts/{id}?suppress=true` remains the per-contact GDPR path (§4.4).

**Rate limiting (M11).** All routes except `/health*` are behind an in-process token bucket keyed by
bearer token (or client IP). Over-limit → `429` + `application/problem+json` + `Retry-After`.
Defaults are generous (`RATE_LIMIT_PER_MINUTE=240`, burst 40); tune via env.

---

## 5. OpenAPI

FastAPI auto-generates `/api/v1/openapi.json` and Swagger UI at `/api/v1/docs` (owner-only in
prod). The spec is exported to `docs/openapi.json` in CI so drift is reviewable. All request /
response models are Pydantic; this document is the human-readable companion, the generated schema
is authoritative once code exists.

---

## 6. Endpoint delivery by milestone

| Milestone | Endpoints introduced |
|---|---|
| M0 Foundations ✅ | `/health*`, `/me`, `/settings`, `/profile` |
| M1 Data core ✅ | `/companies*` (+ `/{id}/jobs`, `/{id}/contacts`), `/jobs*`, `/contacts*` — full CRUD, search, filter, sort, paginate, dedup. `/applications*` deferred (ADR-022). |
| M2 Discovery ✅ | `/pipeline/stages/discovery:run`, `/pipeline/runs*` (+ `/{id}/cancel`), `/pipeline/providers*` |
| M3 Research ✅ | `GET/POST /companies/{id}/research`, `/pipeline/stages/research:run`, `/analytics/ai-spend` |
| M4 Contacts | `/companies/{id}/contacts:discover`, `/contacts/{id}/verify-email` |
| M5 Outreach | `/outreach*`, `/resumes*` |
| M6 Send (manual) | `/email-queue*` (approve, send-now, cancel, pause/resume, status) |
| M7 Bulk + cooldown | `/email-queue` scheduling params, `/settings` sending group |
| M8 Replies | `/threads*`, `/webhooks/gmail`, `/pipeline/stages/reply-scan:run`, `/pipeline/stages/followups:run` |
| M9 Notifications ✅ | `/notifications*` (+ `/{id}`, `/{id}/retry`, `/{id}/resend`, `:test`) |
| M10 Analytics ✅ | `/dashboard/summary`, `/analytics/{funnel,activity,timeline,discovery,research,queue,gmail,events,export}`, `/reports/{kind}`, `/pipeline/stages/daily-report:run` |
| M11 Hardening ✅ | `/admin/dead-letters*`, `/admin/diagnostics`, `/metrics`, `/gdpr/{export,erase}`, `/pipeline/stages/retention:run`; `Idempotency-Key` on all `:run` routes; token-bucket rate limiting |
