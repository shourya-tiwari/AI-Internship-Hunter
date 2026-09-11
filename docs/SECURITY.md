# Security

Threat model and the M11 security review for a **single-operator, self-hosted**
deployment. There is one human (the owner) and one automation principal (n8n via
`SERVICE_TOKEN`). There is no untrusted user population.

## Trust boundaries

| Boundary | Control |
|---|---|
| Public internet → API | Every route requires `require_owner` (owner bearer / Supabase JWT) or `require_owner_or_service` (also accepts `SERVICE_TOKEN`). Only `GET /health` is unauthenticated. |
| n8n → API | `SERVICE_TOKEN` bearer. n8n holds **zero** business logic (ADR-005); a compromised n8n can trigger pipeline stages but not read PII exports or change settings (those are owner-only). |
| API → Postgres | Parameterized SQLAlchemy 2.0 throughout — no string-built SQL. Migrations interpolate only module constants. |
| API → external (LLM / Gmail / channels) | Ports & adapters; outbound only; credentials from env. Circuit breakers cap the blast radius of a hostile/broken upstream. |
| Tokens at rest | `oauth_tokens.access_token` / `refresh_token` are **Fernet ciphertext** (`core/crypto`, `TOKEN_ENCRYPTION_KEY`), decrypted only in the dispatcher / refresh path. |
| Contact PII | Public-data-only collection, provenance on every field, no guessed emails sent, suppression enforced at write **and** at send, GDPR erasure available. See `docs/compliance.md`. |

## Authentication & authorization

- `AUTH_MODE=dev` — a static `DEV_OWNER_TOKEN` (self-hosted single user). `AUTH_MODE=supabase` —
  RS256/HS256 JWT verification against `SUPABASE_JWT_SECRET`, `aud` checked.
- `SERVICE_TOKEN` is a shared secret, constant-time compared, scoped to `/pipeline/*`,
  `/health/ready`, run polling, and the metrics/diagnostics reads.
- No role hierarchy — there is exactly one privileged user. Admin/GDPR/settings routes are
  `require_owner` (service token is **not** sufficient).

## M11 security review — result

A focused review of the `feat/m11-production-hardening` diff (circuit breaker, dead-letter queue,
Idempotency-Key replay, retention purge, metrics/diagnostics, rate limiter, optional OTel) found
**no HIGH or MEDIUM severity vulnerabilities** at ≥0.8 confidence.

Verified during the review:

- **`/gdpr/export` & `/gdpr/erase`** — `require_owner`; `email` flows only into parameterized
  queries and `SuppressionService`. No injection. Returning PII by email is the intended Subject
  Access Request behaviour and is owner-only.
- **Idempotency-Key** — hashed with `sha256(key\|method\|path)`, scoped per route, looked up
  **after** auth. Cached body is our own typed envelope, re-parsed with Pydantic (no deserialization
  gadget). Single operator → no cross-principal poisoning.
- **Dead-letter requeue** — re-dispatch is gated by a fixed task-name allow-list
  (`_REQUEUE_DISPATCH`); an unknown task name is rejected. Not an arbitrary-task primitive.
- **`/metrics` / `/admin/diagnostics`** — `require_owner_or_service`; exposition interpolates only
  internal constants (breaker names, enum values). No PII, no secrets, no metric injection.
- **Retention purge** — parameterized `DELETE`/`UPDATE`; windows are floored so a mis-set `0`
  cannot wipe a table; `suppression_list` is never touched; reachable only by owner/service/Beat.
- **Rate limiter** — bucketing only, makes no auth decision; static 429 body.

### Residual / accepted risk

- **Dead-letter tracebacks may capture sensitive strings.** `dead_letter_tasks.traceback` stores
  `str(einfo)` for a failed task. SQLAlchemy masks DB URL passwords as `***` and psycopg does not
  echo the DSN password, so practical secret exposure is minimal. The row is **owner-only** and
  swept by the retention job. *Guidance: discard dead letters promptly once handled; do not let the
  table accumulate.*
- **No confirmation step on `/gdpr/erase` or destructive admin routes.** Acceptable — the only
  caller is the operator, and the action is auditable via `activity_log` + the suppression entry.
- **In-process rate-limit bucket / circuit-breaker state is per-container.** Fine for the
  single-container deploy; would need Redis if the API is ever scaled out.

## Hardening checklist (in place)

- [x] All secrets from env, none in code (`ruff` `S`-rules; `config.py` dev defaults are non-secret).
- [x] Fernet encryption for OAuth tokens at rest.
- [x] `problem+json` errors — no stack traces to clients; unhandled exceptions → generic 500.
- [x] CORS locked to `CORS_ORIGINS` (default `http://localhost:3000`).
- [x] Correlation id on every request + structured JSON logs (no secret logging).
- [x] API rate limiting (token bucket, `/health` exempt).
- [x] Idempotency-Key on all pipeline trigger endpoints.
- [x] Circuit breakers on every external call; state surfaced in `/metrics`.
- [x] Dependency lint via CI; `pip-audit` / Dependabot recommended on the deploy repo.
- [x] Optional OpenTelemetry (off by default; no PII in span attributes by construction).

## Reporting

This is a personal project with one user. Security concerns: open a private issue on the repo.
