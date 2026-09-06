# AI Internship Hunter - backend

FastAPI application + Celery worker. All business logic lives here; n8n only
orchestrates (DECISIONS.md ADR-005).

## Layout

```
app/
  main.py            FastAPI factory
  cli.py             operator CLI (python -m app.cli)
  core/              config, db, logging, errors, security, pagination, responses
  api/v1/            router aggregation + non-domain endpoints (health, meta)
  domains/           profile, settings, email  (models / schemas / repository / service / router)
  workers/           celery app + beat + tasks
migrations/          Alembic
tests/
```

## Local development

Prerequisites: Python 3.12+, a reachable PostgreSQL and Redis (use the repo's
`docker compose --profile local up db redis`).

```bash
python -m venv .venv
.venv/Scripts/activate           # Windows;  source .venv/bin/activate on POSIX
pip install -e ".[dev]"
cp .env.example .env             # edit as needed

python -m app.cli db upgrade     # apply migrations
uvicorn app.main:app --reload    # http://localhost:8000/api/v1/docs

# worker + beat (separate shells)
celery -A app.workers.celery_app.celery_app worker -l info
celery -A app.workers.celery_app.celery_app beat -l info
```

## Quality gates

```bash
ruff check .
ruff format --check .
mypy .
lint-imports                     # module boundary contracts
pytest                           # needs TEST_DATABASE_URL or DATABASE_URL + "_test"
```

## Configuration

Environment config (secrets, connection strings) is in `app/core/config.py`.
Runtime behaviour knobs (send caps, enabled providers, prompt versions) live in the
`settings` **table** and are edited via `PATCH /api/v1/settings` - defaults in
`app/domains/settings/defaults.py`.
