# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Current state

**M0, M1, and M2 are complete.** M0 + M1 are merged to `main`; M2 is on branch
`feat/m2-discovery-framework`. Implemented so far: FastAPI + Celery backend, Next.js frontend,
Docker Compose, CI; manual CRUD (+ search / filter / sort / paginate / dedup) for **companies,
contacts, jobs**; the **discovery framework** — `PoliteClient`, 7 source providers
(greenhouse/lever/ashby/yc/rss/careers_page/vc_portfolio) behind a settings-driven registry, a
deterministic company **scoring engine**, the `pipelines/discovery` stage (async fetch / sync
persist), `pipeline_runs`/`stage_runs` tracking, the `/pipeline/*` API, a Celery task + CLI, an
n8n daily-discovery workflow, and Providers + Discovery UI pages. **M3 (AI company research) is
next.** Track progress in `docs/TASKS.md`; per-milestone notes in `CHANGELOG.md`.

## Commands

Backend (`cd backend`, venv active, local Postgres + Redis running):

| Task | Command |
|---|---|
| Install | `pip install -e ".[dev]"` |
| Run API | `uvicorn app.main:app --reload` → http://localhost:8000/api/v1/docs |
| Worker / Beat | `celery -A app.workers.celery_app.celery_app worker -l info` / `... beat -l info` |
| Migrate | `python -m app.cli db upgrade` |
| CLI | `python -m app.cli --help` |
| Lint + format | `ruff check . && ruff format --check .` |
| Types | `mypy .` |
| Module boundaries | `lint-imports` |
| Tests | `pytest` (needs `TEST_DATABASE_URL`, or `DATABASE_URL` + `_test` suffix) |
| Single test | `pytest tests/test_settings.py::test_patch_settings_persists` |

Frontend (`cd frontend`): `npm install`, `npm run dev` / `lint` / `typecheck` / `test` / `build`.

Full stack: `docker compose -f infra/docker-compose.yml up --build` (bundled Postgres; 8 services).

All checks also run in `.github/workflows/ci.yml`. Tests are hermetic — no network, no n8n.

## Documentation map — read before working

| Doc | What it covers |
|---|---|
| `docs/PROJECT_OVERVIEW.md` | Product spec. **Source of truth for scope.** 9 core features + stretch features + guiding principles. |
| `docs/ARCHITECTURE.md` | System design: modules, pipeline, providers, AI, email subsystem, scheduling, request flows. |
| `docs/DATABASE.md` | Full Postgres schema — tables, relationships, indexes, rationale. |
| `docs/API_SPEC.md` | Planned REST API (`/api/v1`), auth, errors, endpoint-by-milestone. |
| `docs/ROADMAP.md` | Milestones M0–M11, each independently testable, with completion criteria. |
| `docs/TASKS.md` | Hierarchical checklist per milestone × track. Keep boxes updated in the same PR as the work. |
| `docs/DECISIONS.md` | ADR log (ADR-001…019) + open questions. Add an ADR for any non-trivial choice. |

## What is being built

An autonomous, **single-user** pipeline that discovers AI/ML companies, finds engineering
decision-makers, researches each company with an LLM, generates personalized outreach +
follow-ups, sends email on a randomized human-like schedule, tracks replies and the application
lifecycle, and reports via a dashboard + notifications.

## Architecture in one screen (see `docs/ARCHITECTURE.md` for detail)

- **Modular monolith** — one FastAPI backend (+ Celery worker/beat from the same image). Strict
  in-code module boundaries (`import-linter`); domains never import each other's internals, only
  each other's `service` API + domain events. `[ADR-002]`
- **The service layer is the core.** API routers, the `app.cli`, Celery tasks, and n8n (via HTTP)
  are all thin entrypoints calling the same services.
- **n8n is the primary orchestrator; it holds ZERO business logic.** `[ADR-005]` It only does
  cron, stage sequencing, HTTP retries, branching, and workflow-health alerts — calling
  `POST /api/v1/pipeline/stages/{stage}:run` and polling run status. Every stage must be
  idempotent, async-start + pollable, and runnable via `app.cli` so the backend is testable
  without n8n. n8n workflows are version-controlled JSON in `infra/n8n/`.
- **Celery Beat owns only the safety-critical loop** — draining `email_queue` (respecting caps /
  window / cooldown), Gmail watch renewal, transient retries — so sending survives n8n downtime.
- **Ports & adapters for every external system** (`integrations/`): `SourceProvider`,
  `LLMProvider`, Gmail, `EnrichmentProvider`, notification channels. Domain code depends on the
  interface; fakes exist for all of them and CI uses them (no network). `[ADR-003]`
- **Discovery = provider plugins** behind one interface + a registry; enabled set/config in the
  `settings` DB table. v1: greenhouse, lever, ashby, yc, vc_portfolio, careers_page, rss.
  LinkedIn/Wellfound are deferred future plugins, not core. `[ADR-008/011]`

## Cross-cutting rules that touch many modules

- **`email_queue` is a state machine implemented in `domains/email/service.py`, not DB triggers.**
  `[ADR-019]` Every transition emits a domain event and writes an `email_events` row. Direct
  repository status writes are forbidden.
- **Content vs delivery are separate tables**: `outreach_messages` (subject/body/resume/score) ⟂
  `email_queue` (to_email/status/scheduled_for/gmail ids).
- **Company cooldown delays, never drops** `[ADR-009]`. One contact per company per cooldown
  window; siblings sit in `waiting_cooldown` and auto-promote. Tests assert queue-count
  conservation.
- **Manual approval is the default send mode; Bulk is opt-in** (`settings.outreach.default_mode`)
  with full guardrails (random intervals, daily/hourly caps, warmup, cooldown, bounce auto-pause,
  reply-aware sequencing, global emergency stop). `[ADR-013]`
- **Dedup is first-class** at every ingestion point — `core/dedup` (M1): `normalize_domain`
  (tldextract, offline), `normalize_linkedin_url`, `slugify`, `normalize_name_key`, and a
  model-agnostic `DuplicateMatcher` (exact + pg_trgm fuzzy). Each domain's repository has a
  `find_duplicate()`; a hit → `409` + `existing_id`. Domain / LinkedIn / ATS id / posting URL are
  authoritative; fuzzy name is a fallback for domain-less entries only.
- **LLM calls are versioned + cached + metered.** Every stored AI artifact records `model` +
  `prompt_version`; cache key = `sha256(prompt_version + normalized_input)`; `llm_calls` holds the
  cost ledger; a monthly budget cap can pause AI stages. Changing a prompt bumps its version.
  `[ADR-010]`
- **Soft delete only for `companies` and `contacts`** (avoids re-discovery churn); everything else
  hard-deletes; GDPR contact erasure is a hard delete + suppression entry. `[ADR-018]`

## Tech stack (confirmed)

Python 3.12 · FastAPI · SQLAlchemy 2.0 + Alembic · Pydantic v2 · Celery + Redis · Supabase
(Postgres + Auth + Storage) · Next.js App Router + Tailwind + shadcn/ui + TanStack Query ·
OpenAI / OpenRouter · Gmail API · Telegram + Discord · Docker Compose (api, worker, beat, redis,
web, n8n) on Railway / VPS.

## Working conventions

- **Docs move with the code.** A milestone PR checks its `TASKS.md` boxes and updates
  `ARCHITECTURE.md` / `DATABASE.md` / `API_SPEC.md` to match reality. Non-trivial choices get an
  ADR in `DECISIONS.md`.
- **If an implementation decision diverges from `docs/PROJECT_OVERVIEW.md`, update that doc in the
  same change.**
- **Build milestone by milestone** (`docs/ROADMAP.md`). Foundations before features; read/research
  stages before write/send stages; manual sending before bulk. No milestone leaves `main` broken.
- Resolve the relevant **open question** in `docs/DECISIONS.md` before starting a milestone it
  blocks (notably Q1 compliance → M4, Q2 sending domain → M6).

## What to make sure

- Do not make claude the co author while commiting and pushing it to github
- Untrack CLAUDE.md from the git commits