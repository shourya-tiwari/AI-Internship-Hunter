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

| Method | Path | Notes |
|---|---|---|
| GET | `/companies` | 🔒 filters: `status`, `priority`, `ai_domain`, `has_internships`, `hiring_status`, `q` (name search), `in_cooldown`, `created_after` |
| POST | `/companies` | 🔒 manual add `{ name, website?, careers_url?, linkedin_url?, priority? }` → triggers dedup + queues discovery enrich |
| GET | `/companies/{id}` | 🔒 includes latest research summary, counts (jobs, contacts), application stage |
| PATCH | `/companies/{id}` | 🔒 `{ priority?, status?, notes?, cooldown_until?, queue_paused? }` |
| DELETE | `/companies/{id}` | 🔒 soft delete + suppress domain (optional `?suppress=true`) |
| GET | `/companies/{id}/jobs` | 🔒 |
| GET | `/companies/{id}/contacts` | 🔒 |
| GET | `/companies/{id}/research` | 🔒 current research; `?version=` for history |
| POST | `/companies/{id}/research` | 🔒/⚙️ trigger (re)research; `409` if fresh unless `?force=true` |
| POST | `/companies/{id}/contacts:discover` | 🔒/⚙️ run contact discovery for this company |
| GET | `/companies/{id}/threads` | 🔒 conversations |

**Company (list item) shape**

```json
{
  "id": "…", "name": "Acme AI", "slug": "acme-ai", "domain": "acme.ai",
  "website": "https://acme.ai", "careers_url": "https://acme.ai/careers",
  "location": "Bangalore, IN", "size_bucket": "11-50", "funding_stage": "seed",
  "ai_domains": ["llm", "rag"], "hiring_status": "actively-hiring", "has_internships": true,
  "discovery_score": 82.5, "priority": "high", "status": "researched",
  "cooldown_until": null, "queue_paused": false,
  "counts": { "jobs": 3, "internships": 1, "contacts": 4, "contacts_with_email": 2 },
  "application_stage": "queued",
  "created_at": "2026-09-01T09:03:00Z", "updated_at": "2026-09-05T09:10:00Z"
}
```

### 4.3 Jobs

| Method | Path | Notes |
|---|---|---|
| GET | `/jobs` | 🔒 filters: `is_internship`, `is_early_career`, `status`, `company_id`, `posted_after`, `q` |
| GET | `/jobs/{id}` | 🔒 |

### 4.4 Contacts

| Method | Path | Notes |
|---|---|---|
| GET | `/contacts` | 🔒 filters: `company_id`, `role_category`, `email_status`, `is_decision_maker`, `q` |
| POST | `/contacts` | 🔒 manual add `{ company_id, full_name, role_title?, linkedin_url?, email? }` |
| GET | `/contacts/{id}` | 🔒 |
| PATCH | `/contacts/{id}` | 🔒 `{ role_title?, role_category?, email?, email_status?, notes? }` |
| DELETE | `/contacts/{id}` | 🔒 hard erasure (GDPR) + add email to suppression; `204` |
| POST | `/contacts/{id}/verify-email` | 🔒 run verification adapter, update `email_status` |

### 4.5 Outreach messages (content)

| Method | Path | Notes |
|---|---|---|
| GET | `/outreach` | 🔒 filters: `company_id`, `contact_id`, `type`, `status`, `min_score`, `max_score` |
| POST | `/outreach/generate` | 🔒/⚙️ `{ company_id, contact_id, type, mode? }` → generates content + resume match + score. Idempotent. |
| GET | `/outreach/{id}` | 🔒 full body + `score_breakdown` + thread lineage |
| PATCH | `/outreach/{id}` | 🔒 `{ subject?, body?, resume_id? }` sets `edited_by_user=true`, re-scores |
| POST | `/outreach/{id}/regenerate` | 🔒 `{ instructions? }` supersedes current, new content |
| POST | `/outreach/{id}/approve` | 🔒 → creates/updates `email_queue` row to `scheduled` (or `waiting_cooldown`) |
| POST | `/outreach/{id}/reject` | 🔒 `{ reason? }` → message `rejected`, queue row `cancelled` |

**Generate response**

```json
{
  "data": {
    "id": "…", "type": "cold_email", "channel": "email",
    "subject": "Internship — RAG eval tooling at Acme AI",
    "body": "Hi Priya, …",
    "resume_id": "…", "resume_key": "llm",
    "personalization_score": 91,
    "score_breakdown": {
      "checks": [
        { "label": "mentions_product", "passed": true },
        { "label": "mentions_ai_domain", "passed": true },
        { "label": "mentions_recipient_role", "passed": true },
        { "label": "references_recent_news", "passed": true },
        { "label": "specific_contribution", "passed": false }
      ],
      "notes": "Could name a concrete first project."
    },
    "model": "…", "prompt_version": "outreach_v2", "status": "draft"
  }
}
```

### 4.6 Email queue (delivery)

| Method | Path | Notes |
|---|---|---|
| GET | `/email-queue` | 🔒 filters: `status`, `mode`, `company_id`, `scheduled_before`, `scheduled_after` |
| GET | `/email-queue/{id}` | 🔒 includes `events[]` (audit trail) and message snapshot |
| POST | `/email-queue/{id}/approve` | 🔒 manual-mode approval → `scheduled` |
| POST | `/email-queue/{id}/send-now` | 🔒 skip cooldown + window, dispatch immediately. Idempotent. `409` if not sendable. Still checks suppression + global pause. |
| POST | `/email-queue/{id}/cancel` | 🔒 `{ reason? }` → `cancelled` (any non-terminal state) |
| PATCH | `/email-queue/{id}` | 🔒 `{ scheduled_for?, priority? }` reschedule / reorder |
| POST | `/email-queue:pause` | 🔒 **global emergency stop** — sets `settings.sending.global_paused=true`; nothing sends |
| POST | `/email-queue:resume` | 🔒 clears global pause |
| GET | `/email-queue/status` | 🔒 `{ global_paused, sent_today, daily_cap, sent_this_hour, hourly_cap, window, next_send_at, counts_by_status }` |

### 4.7 Threads & replies

| Method | Path | Notes |
|---|---|---|
| GET | `/threads` | 🔒 filters: `status`, `sentiment`, `company_id`, `followup_due_before` |
| GET | `/threads/{id}` | 🔒 full message history (outbound + inbound), research context link |
| PATCH | `/threads/{id}` | 🔒 `{ status?, sentiment?, max_followups?, next_followup_at? }` |
| POST | `/threads/{id}/draft-reply` | 🔒 generate contextual reply draft → `outreach_messages` type `reply_draft` |
| POST | `/threads/{id}/resume-queue` | 🔒 after a reply pause: move that company's `waiting_cooldown(reply_pause)` rows back to `scheduled` |
| POST | `/threads/{id}/cancel-queue` | 🔒 cancel that company's remaining queued outreach |

### 4.8 Applications (pipeline board)

| Method | Path | Notes |
|---|---|---|
| GET | `/applications` | 🔒 filters: `stage`, `outcome`, `next_action_before`. Supports `?group_by=stage` for board view |
| GET | `/applications/{id}` | 🔒 stage history, linked company/job/contact, threads |
| PATCH | `/applications/{id}` | 🔒 `{ stage?, outcome?, next_action?, next_action_at?, notes? }` — writes `application_stage_history` |

### 4.9 Dashboard & analytics

| Method | Path | Notes |
|---|---|---|
| GET | `/dashboard/summary` | 🔒 all headline counts (companies, contacts, emails, interviews) + rates |
| GET | `/analytics/funnel` | 🔒 stage conversion + time-in-stage |
| GET | `/analytics/weekly` | 🔒 `?week=2026-W36` latest weekly rollup |
| GET | `/reports/daily` | 🔒 `?date=2026-09-06` → `{ stats, rendered_md }` |
| GET | `/reports/weekly` | 🔒 `?week=2026-W36` |
| GET | `/analytics/ai-spend` | 🔒 LLM cost by day / purpose vs monthly budget |

**`/dashboard/summary` shape**

```json
{
  "data": {
    "companies": { "total": 210, "dream": 6, "high": 40, "applied": 55, "pending": 30 },
    "contacts":  { "found": 380, "with_email": 190, "contacted": 120, "waiting": 44 },
    "emails":    { "drafted": 12, "waiting_approval": 5, "scheduled": 18, "sent": 220, "replies": 24, "bounced": 7 },
    "interviews":{ "screening": 3, "technical": 2, "hr": 1, "offer": 0, "rejected": 5 },
    "rates":     { "reply_rate": 0.109, "interview_rate": 0.027, "offer_rate": 0.0 },
    "sending":   { "global_paused": false, "sent_today": 14, "daily_cap": 30 }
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
| GET | `/resumes` | 🔒 |
| POST | `/resumes` | 🔒 `multipart`: `file`, `key`, `label`, `tags[]`, `is_default?` |
| DELETE | `/resumes/{id}` | 🔒 `409` if referenced by a scheduled queue row |

**Key settings groups**: `sending` (`default_mode`, `daily_cap`, `hourly_cap`,
`per_company_cooldown_days`, `window` `{start,end,timezone}`, `min_gap_seconds`,
`max_gap_seconds`, `warmup`, `global_paused`), `followups` (`enabled`, `max`, `gap_days_1`,
`gap_days_2`), `providers` (`enabled[]`, per-provider config), `ai` (`monthly_budget_usd`,
`prompt_versions`, `personalization_threshold`, `model_routing`), `scoring` (rubric weights),
`notifications` (per event×channel toggles + channel credentials handles).

### 4.11 Pipeline control (⚙️ n8n + 🔒 UI)

| Method | Path | Notes |
|---|---|---|
| POST | `/pipeline/stages/{stage}:run` | ⚙️/🔒 start a stage. Body `{ correlation_id?, params? }`. Returns `202` + `{ run_id, status: "running" }`. Idempotent per `Idempotency-Key`. |
| GET | `/pipeline/runs` | 🔒 filters: `kind`, `status`, `started_after` |
| GET | `/pipeline/runs/{run_id}` | ⚙️/🔒 poll target for n8n |
| POST | `/pipeline/runs/{run_id}:cancel` | 🔒 best-effort cancel |
| GET | `/pipeline/providers` | 🔒 discovery providers + enabled state + last run stats |
| PATCH | `/pipeline/providers/{key}` | 🔒 `{ enabled?, config? }` |

`{stage}` ∈ `discovery` · `research` · `contact-discovery` · `outreach-gen` · `reply-scan` ·
`followups` · `daily-report` · `weekly-analytics`.

**Stage run status shape** (n8n polls this)

```json
{
  "data": {
    "run_id": "…", "kind": "daily_discovery", "trigger": "n8n",
    "status": "success",
    "stats": { "providers_ok": 6, "providers_failed": 1, "companies_found": 140,
               "companies_new": 9, "jobs_new": 22, "skipped_dupe": 118 },
    "next": ["research"],
    "errors": [ { "scope": "provider:vc:accel", "message": "layout changed: 0 rows" } ],
    "started_at": "2026-09-06T09:00:03Z", "finished_at": "2026-09-06T09:04:11Z"
  }
}
```

### 4.12 Webhooks (🌐)

| Method | Path | Notes |
|---|---|---|
| POST | `/webhooks/gmail` | Gmail Pub/Sub push. Verifies Google JWT + shared secret. Enqueues history sync. Always `200` quickly. |
| POST | `/webhooks/n8n/{event}` | Optional callback channel for n8n (e.g. `approval-decision`). Service token. |

### 4.13 Notifications

| Method | Path | Notes |
|---|---|---|
| GET | `/notifications` | 🔒 recent, filter `status`, `event_type`, `channel` |
| POST | `/notifications:test` | 🔒 `{ channel }` send a test message |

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
| M0 Foundations | `/health*`, `/me`, `/settings`, `/profile` |
| M1 Data core | `/companies*`, `/jobs*`, `/contacts*` (CRUD + manual add) |
| M2 Discovery | `/pipeline/stages/discovery:run`, `/pipeline/runs*`, `/pipeline/providers*` |
| M3 Research | `/companies/{id}/research`, `/pipeline/stages/research:run`, `/analytics/ai-spend` |
| M4 Contacts | `/companies/{id}/contacts:discover`, `/contacts/{id}/verify-email` |
| M5 Outreach | `/outreach*`, `/resumes*` |
| M6 Send (manual) | `/email-queue*` (approve, send-now, cancel, pause/resume, status) |
| M7 Bulk + cooldown | `/email-queue` scheduling params, `/settings` sending group |
| M8 Replies | `/threads*`, `/webhooks/gmail`, `/pipeline/stages/reply-scan:run`, `/pipeline/stages/followups:run` |
| M9 Notifications | `/notifications*` |
| M10 Analytics | `/dashboard/summary`, `/analytics/*`, `/reports/*` |
