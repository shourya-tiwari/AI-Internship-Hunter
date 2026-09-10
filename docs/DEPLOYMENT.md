# Deployment

Single-tenant deployment of AI Internship Hunter — one Docker Compose project on a
VPS (or Railway). No Kubernetes, no multi-region. Target: **`./infra/deploy.sh`
from a clean checkout brings up a working system.**

## Topology

`infra/docker-compose.yml` runs 8 services from 3 images:

| Service | Image | Role |
|---|---|---|
| `api` | `Dockerfile.api` | FastAPI (uvicorn) — the service layer |
| `worker` | `Dockerfile.worker` | Celery worker — pipeline stages, dispatcher, delivery loops |
| `beat` | `Dockerfile.worker` | Celery Beat — the safety-critical schedule (send drain, token refresh, notification delivery, nightly retention) |
| `web` | `Dockerfile.web` | Next.js frontend |
| `redis` | `redis:7` | Celery broker + result backend |
| `postgres` | `postgres:16` | bundled for self-hosted; **drop it and point `DATABASE_URL` at Supabase in production** (ADR-021) |
| `n8n` | `n8nio/n8n` | orchestration — cron + stage sequencing only (ADR-005) |

`api`, `worker`, and `beat` are the **same codebase**; only the entrypoint differs.

## First deploy

```bash
git clone <repo> && cd AI-Internship-Hunter
cp .env.example .env            # then fill in the secrets below
./infra/deploy.sh               # build → migrate → up → health gate
./infra/n8n/import-workflows.sh # N8N_URL + N8N_API_KEY env, imports all workflows (inactive)
```

Then, in the app:
1. `POST`/UI: complete the candidate **profile** (`/profile`) and upload a resume.
2. Connect **Gmail** at `/settings/gmail` (dedicated Workspace account on `GMAIL_SENDING_DOMAIN`).
3. Set send caps / mode / notification routes under `settings` (see `docs/API_SPEC.md §4.10/§4.13`).
4. Activate the n8n workflows you want (`10-daily-discovery`, `20-*`, `30-daily-report`, `40-retention`).

## Required environment

Secrets (never commit — see `docs/RUNBOOK.md` for rotation):

| Var | Purpose |
|---|---|
| `DATABASE_URL` | Postgres DSN (Supabase in prod) |
| `REDIS_URL` | Redis DSN |
| `DEV_OWNER_TOKEN` / Supabase JWT config | operator auth (`AUTH_MODE=dev` or `supabase`) |
| `SERVICE_TOKEN` | shared secret n8n presents on `/pipeline/*` |
| `TOKEN_ENCRYPTION_KEY` | Fernet key for `oauth_tokens` at rest (`Fernet.generate_key()`) |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | Gmail OAuth client for the sending account |
| `GMAIL_SENDING_DOMAIN` | Workspace domain the sending account + `profile.from_email` must belong to |
| `OPENAI_API_KEY` and/or `OPENROUTER_API_KEY` | LLM (omit → deterministic offline provider) |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` / `DISCORD_WEBHOOK_URL` / `NOTIFY_EMAIL_TO` | notification channels (all optional) |
| `N8N_BASIC_AUTH_*` | n8n console auth |

Optional M11 knobs: `OTEL_ENABLED` + `OTEL_EXPORTER_OTLP_ENDPOINT` (needs the `otel` extra —
`pip install -e ".[otel]"` baked into a custom image), `RATE_LIMIT_*`, `READINESS_CHECKS`
(default `database`; set `database,redis` in prod).

## Migrations & release ordering

- **Migrations run before the new code rolls** (`deploy.sh` step 3, a one-shot `api` container).
- Every migration must be **backwards-compatible with the currently running release** — additive
  columns/tables, widened CHECKs, new nullable fields. Never drop a column in the same release that
  stops writing it; split into two releases. (M11's `0011` only adds tables + widens a CHECK.)
- `python -m app.cli db upgrade` is idempotent; `db current` shows the applied head.
- Rollback: `docker compose down api worker beat web`, `git checkout <previous-tag>`,
  `./infra/deploy.sh`. Down-migrations exist but prefer rolling **forward** with a fix.

## Health & readiness

- `GET /api/v1/health` — liveness, unauthenticated (n8n `00-ping-backend`, `deploy.sh` gate).
- `GET /api/v1/health/ready` — readiness, owner/service; checks every dependency in
  `READINESS_CHECKS`. 503 until all green.
- `GET /api/v1/metrics` — Prometheus text (queue depth, send rate, AI spend, notification/pipeline
  failures, dead-letter depth, circuit-breaker state). Point your scraper here.
- `GET /api/v1/admin/diagnostics` — the same numbers as JSON + the running version.

## CI

`.github/workflows/ci.yml` — three jobs, all required to merge:
- **backend**: ruff (lint + format), mypy `--strict`, import-linter, `alembic upgrade head` on a
  throwaway DB, `pytest` (hermetic — no network, no n8n), OpenAPI export.
- **frontend**: prettier, `tsc --noEmit`, vitest, `next build`.
- **images**: builds all three Dockerfiles (no push).
