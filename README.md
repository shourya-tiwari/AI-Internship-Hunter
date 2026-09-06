# AI Internship Hunter

An autonomous, single-operator pipeline that discovers AI/ML companies, finds engineering
decision-makers, researches each company with an LLM, generates personalized outreach, sends
email on a safe randomized schedule, tracks replies and the application lifecycle, and reports
via a dashboard and notifications.

Status: **milestone M0 (walking skeleton).** See [`docs/ROADMAP.md`](docs/ROADMAP.md) for the plan
and [`docs/PROJECT_OVERVIEW.md`](docs/PROJECT_OVERVIEW.md) for the product spec.

## Repository layout

```
backend/    FastAPI app + Celery worker (all business logic lives here)
frontend/   Next.js dashboard
infra/      Dockerfiles, docker-compose, n8n workflow exports
docs/       PROJECT_OVERVIEW, ARCHITECTURE, DATABASE, API_SPEC, ROADMAP, TASKS, DECISIONS
```

## Quick start (full stack)

Requires Docker.

```bash
cp .env.example .env          # edit DEV_OWNER_TOKEN / OWNER_EMAIL at least
docker compose -f infra/docker-compose.yml up --build
```

| Service | URL |
|---|---|
| API (docs) | http://localhost:8000/api/v1/docs |
| Frontend | http://localhost:3000 |
| n8n | http://localhost:5678 |

Sign in to the frontend with the value of `DEV_OWNER_TOKEN` (dev auth mode). Switch to Supabase
Auth by setting `NEXT_PUBLIC_SUPABASE_*` and `AUTH_MODE=supabase`.

In production the bundled `db` service is dropped and `DATABASE_URL` points at Supabase; the rest
of the stack is unchanged (ARCHITECTURE.md §13).

## Developing a component

- Backend: [`backend/README.md`](backend/README.md)
- Frontend: `cd frontend && npm install && npm run dev`

## How it is built

Modular monolith, hexagonal integrations, n8n-orchestrated pipeline. Architectural choices are
recorded in [`docs/DECISIONS.md`](docs/DECISIONS.md). Every milestone keeps `main` deployable and
updates the docs in the same change.
