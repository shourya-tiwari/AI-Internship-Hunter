# Getting Started

This is the owner's setup and operating guide for **AI Internship Hunter** — from a
fresh machine to a fully operational pipeline.

It is written for the **single operator** (you). There is no multi-user setup.

> **Two ways to run it.** The **Docker Compose** path (recommended) brings up the
> whole stack — API, worker, Beat, frontend, Postgres, Redis, n8n — with one
> command and runs migrations automatically. The **local dev** path runs the
> backend and frontend directly on your machine against a Dockerised Postgres +
> Redis. Both are covered below.
>
> **Fastest start:** `./start.ps1` (Windows) or `./start.sh` (Mac/Linux/WSL) at the
> repo root does the whole Docker Compose path for you — creates `.env`,
> generates the three required secrets, builds, starts, waits for health, and
> prints the URLs + your login token. `-Down` / `--down`, `-Logs` / `--logs`, and
> `-Reset` / `--reset` (wipes data) are also available. §3d below is what it runs
> under the hood, for anyone who wants to do it by hand or understand each step.

---

## 1. Prerequisites

### Required software

| Tool | Version | Why | Check |
|---|---|---|---|
| **Docker** + Docker Compose v2 | Docker 24+, Compose v2 (`docker compose`, not `docker-compose`) | Runs the whole stack; also runs Postgres + Redis for local dev | `docker --version && docker compose version` |
| **Git** | any recent | Clone the repo | `git --version` |
| **Python** | **3.12.x** exactly (`requires-python = ">=3.12"`, CI pins 3.12) | Local backend dev, the operator CLI, generating the encryption key | `python --version` |
| **Node.js** | **20.x** (Dockerfile + CI use node 20) | Local frontend dev | `node --version` |
| **`jq`** and **`curl`** | any | `infra/n8n/import-workflows.sh` | `jq --version` |
| **`dig`** / `nslookup` | any | Verifying DNS records for the sending domain | — |

Nothing else is required — the project pins its Python and Node deps in
`backend/pyproject.toml` and `frontend/package-lock.json`.

### Required accounts / services

| Service | Required? | Used for |
|---|---|---|
| **A dedicated Google Workspace account** on a domain you control | **Required to send email.** The pipeline works fully in draft/approval mode without it. | Sending outreach + reading replies via the Gmail API |
| **Google Cloud project** | Required for Gmail | Hosts the OAuth client (client id / secret) |
| **PostgreSQL 16** | Required | Primary datastore. Bundled in Docker Compose; **Supabase** in production. |
| **Redis 7** | Required | Celery broker + result backend. Bundled in Docker Compose. |
| **n8n** | Optional but recommended | Cron + stage sequencing. Bundled in Docker Compose. The app is fully usable without it (trigger stages from the UI / CLI). |
| **Supabase** | Optional | Managed Postgres in production, and optionally Supabase Auth instead of the dev token. |
| **OpenAI** and/or **OpenRouter** API key | Optional | Real LLM research + outreach. **With no key the deterministic offline provider is used** — everything runs, output is templated rather than model-generated. |
| **Telegram bot** and/or **Discord webhook** | Optional | Push notifications. Email notifications reuse the Gmail account. |

### Required API keys / secrets — summary

| Secret | Required? | Where it comes from |
|---|---|---|
| `DEV_OWNER_TOKEN` | Required (dev auth) | You choose it — any long random string. This is your login. |
| `SERVICE_TOKEN` | Required | You choose it — any long random string. n8n presents it on pipeline calls. |
| `TOKEN_ENCRYPTION_KEY` | Required **before connecting Gmail** | Generate: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | Required to send email | Google Cloud Console → APIs & Services → Credentials → OAuth client ID (Web application) |
| `OPENAI_API_KEY` / `OPENROUTER_API_KEY` | Optional | platform.openai.com / openrouter.ai |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | Optional | @BotFather / `getUpdates` |
| `DISCORD_WEBHOOK_URL` | Optional | Discord channel → Integrations → Webhooks |
| `SUPABASE_URL` / `SUPABASE_JWT_SECRET` | Only if `AUTH_MODE=supabase` | Supabase project → Settings → API |

### Google Workspace / Gmail requirements

To send real email you need, in order:

1. **A Google Workspace domain you control** — e.g. `outreach.yourdomain.com` or a
   dedicated domain like `yourname-hire.com`. **Do not use your personal Gmail**
   and **do not use the domain you receive on** (`[ADR-028]`, Q2). This account's
   address (and `profile.from_email`) must belong to `GMAIL_SENDING_DOMAIN`.
2. **A Google Cloud project** with the **Gmail API enabled**.
3. **An OAuth 2.0 Client ID** of type **Web application**, with an authorised
   redirect URI of exactly:
   - local: `http://localhost:3000/settings/gmail/callback`
   - production: `https://<your-frontend-host>/settings/gmail/callback`
4. **OAuth consent screen** configured (Internal user type is fine for Workspace).
   The app requests these scopes (`app/integrations/gmail/base.py`):
   `gmail.send`, `gmail.readonly`, `openid`, `email`.
5. **DNS on `GMAIL_SENDING_DOMAIN`**: SPF, DKIM (via Google Admin), and DMARC —
   see `docs/DELIVERABILITY.md`. **Set these before sending anything.**

You connect the account later, from the UI, at **Settings → Gmail** — you never
paste tokens by hand. Tokens are stored **Fernet-encrypted** at rest.

### n8n requirements

- Runs at **http://localhost:5678** (bundled) behind basic auth
  (`N8N_BASIC_AUTH_USER` / `N8N_BASIC_AUTH_PASSWORD`, default `admin` / `change-me`).
- Needs two env values to call the backend: `N8N_API_BASE_URL` (default
  `http://api:8000` — the API's name on the compose network) and `SERVICE_TOKEN`
  (must match the backend's).
- Set `GENERIC_TIMEZONE` so the cron schedules fire in your local time
  (default `Asia/Kolkata`).
- To import the version-controlled workflows you need an **n8n API key** (n8n →
  Settings → n8n API → Create an API key).
- n8n holds **zero business logic** (`[ADR-005]`) — it only does cron, stage
  sequencing, HTTP retries, and workflow-health alerts. The system is fully
  operable without it.

### Supabase / Postgres requirements

- **Local / self-hosted:** the bundled `db` service (Postgres 16) is enough. No
  action needed.
- **Production:** create a Supabase project, then set `DATABASE_URL` to its
  connection string using the **`postgresql+psycopg://`** scheme, e.g.
  `postgresql+psycopg://postgres:<pw>@db.<ref>.supabase.co:5432/postgres`.
  Drop the bundled `db` service (`[ADR-021]`). Supabase PITR is your backup.
- The `pg_trgm`, `pgcrypto`, `citext`, and `unaccent` extensions are created by
  migration `0001` / `0010` — no manual `CREATE EXTENSION` needed (Supabase
  allows these).

### Other external dependencies

None. Discovery fetches public ATS pages / RSS with a polite client; there are no
paid data providers in the default configuration (Hunter.io is supported but
disabled unless you add a key).

---

## 2. Environment setup

Configuration is split in two:

- **Environment config** (`.env`) — secrets, connection strings, deploy flags.
  Loaded by `app/core/config.py`. **This is what this section covers.**
- **Runtime behaviour knobs** (send caps, enabled providers, prompt versions,
  retention windows, notification routes) — live in the **`settings` database
  table**, seeded from `app/domains/settings/defaults.py`, and edited at runtime
  via `PATCH /api/v1/settings`. See §4 and §7.

### The `.env` file

For **Docker Compose** the file is **`.env` at the repo root** (compose reads it
automatically). Start from the template:

```bash
cp .env.example .env
```

For **local backend dev** there is also `backend/.env` (`cp backend/.env.example backend/.env`)
and for **local frontend dev** `frontend/.env.local` (`cp frontend/.env.example frontend/.env.local`).

### Every variable

Legend: **R** = required, **O** = optional, **D** = safe to leave at the default.

#### Core

| Variable | R/O/D | Default | Where it comes from / notes |
|---|---|---|---|
| `ENVIRONMENT` | D | `local` | `local` \| `ci` \| `staging` \| `production`. Only affects logging/labels. |
| `DEBUG` | D | `false` | Extra detail in local dev. Never `true` in production. |
| `AUTH_MODE` | R | `dev` | `dev` (login with `DEV_OWNER_TOKEN`) or `supabase` (email/password). |
| `DEV_OWNER_TOKEN` | R (dev) | `dev-owner-token` | **You choose it.** Any long random string, e.g. `openssl rand -hex 24`. This is your login and your API bearer token. |
| `SERVICE_TOKEN` | R | `dev-service-token` | **You choose it.** Any long random string. n8n presents it on `/pipeline/*`. Must match on both the backend and n8n. |
| `OWNER_EMAIL` | O | — | Your email, used only for attribution/identification. |
| `CORS_ORIGINS` | D | `http://localhost:3000` | Comma-separated. Add your production frontend URL there. |
| `LOG_JSON` | D | `true` (compose) / `false` (backend local) | JSON logs in prod, pretty in local. |
| `LOG_LEVEL` | D | `INFO` | `DEBUG` while troubleshooting. |

#### Database & Redis

| Variable | R/O/D | Default | Notes |
|---|---|---|---|
| `DATABASE_URL` | R | compose: `postgresql+psycopg://aih:aih@db:5432/aih` · local: `...@localhost:5432/aih` | **Must use the `postgresql+psycopg://` scheme.** Point at Supabase in production. |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | D (compose only) | `aih` / `aih` / `aih` | Only used by the bundled `db` service. Change the password for anything internet-exposed. |
| `TEST_DATABASE_URL` | O | `DATABASE_URL` + `_test` | Only for running the test suite. |
| `REDIS_URL` | R | compose: `redis://redis:6379/0` · local: `redis://localhost:6379/0` | Celery broker + backend. |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` / `DB_ECHO` | D | `5` / `10` / `false` | Tune only under load. |

#### Auth (Supabase — only if `AUTH_MODE=supabase`)

| Variable | R/O/D | Notes |
|---|---|---|
| `SUPABASE_URL` | R (supabase) | Supabase project → Settings → API → Project URL |
| `SUPABASE_JWT_SECRET` | R (supabase) | Supabase project → Settings → API → JWT Secret |
| `SUPABASE_JWT_AUD` | D (`authenticated`) | Rarely changed |
| `NEXT_PUBLIC_SUPABASE_URL` / `NEXT_PUBLIC_SUPABASE_ANON_KEY` | R (supabase) | Frontend — the anon/public key, safe to expose |

#### LLM / AI research

| Variable | R/O/D | Default | Notes |
|---|---|---|---|
| `AI_OFFLINE` | D | `true` (examples) | `true` → always use the deterministic `EchoLLMProvider` (no spend, no network). Set `false` to use a real provider. |
| `OPENAI_API_KEY` | O | — | platform.openai.com. If set and `AI_OFFLINE=false`, used per `settings["ai.model_routing"]`. |
| `OPENROUTER_API_KEY` | O | — | openrouter.ai. Used as the fallback route. |
| `OPENAI_BASE_URL` / `OPENROUTER_BASE_URL` | D | provider defaults | Override for a proxy. |
| `OPENROUTER_REFERER` / `OPENROUTER_TITLE` | O | — / `AI Internship Hunter` | OpenRouter attribution headers. |
| `AI_HTTP_TIMEOUT` | D | `60.0` | Seconds. |

> Monthly spend is capped by `settings["ai.monthly_budget_usd"]` (default **$20**),
> not by env. Exceeding it pauses AI stages and emits `sending_auto_paused`.

#### Gmail sending

| Variable | R/O/D | Default | Notes |
|---|---|---|---|
| `TOKEN_ENCRYPTION_KEY` | **R before connecting Gmail** | — | `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Losing it means re-connecting Gmail (a 2-minute flow), not data loss. |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | R (to send) | — | Google Cloud → Credentials → OAuth client (Web). |
| `GOOGLE_OAUTH_REDIRECT_URI` | R (to send) | `http://localhost:3000/settings/gmail/callback` | Must be **exactly** registered on the OAuth client. Use your prod frontend host in production. |
| `GMAIL_SENDING_DOMAIN` | O (recommended) | `""` (skip the check) | The Workspace domain the connected account + `profile.from_email` must belong to. Empty = no validation. |
| `GMAIL_HTTP_TIMEOUT` | D | `30.0` | Seconds. |

#### Outreach / resumes

| Variable | R/O/D | Default | Notes |
|---|---|---|---|
| `RESUME_STORAGE_DIR` | D | local: `./var/resumes` · compose: `/data/resumes` | Where uploaded resume files are stored on disk. Back this directory up. |

#### Notifications (all optional — an unconfigured channel is silently skipped)

| Variable | Notes |
|---|---|
| `TELEGRAM_BOT_TOKEN` | From @BotFather (`/newbot`). |
| `TELEGRAM_CHAT_ID` | Your user/chat id. Message the bot, then `curl https://api.telegram.org/bot<TOKEN>/getUpdates` and read `.result[].message.chat.id`. |
| `DISCORD_WEBHOOK_URL` | Discord channel → Edit Channel → Integrations → Webhooks → New Webhook → Copy URL. |
| `NOTIFY_EMAIL_TO` | Address the "email" notification channel sends to. Falls back to the connected Gmail account if unset. |
| `NOTIFY_HTTP_TIMEOUT` | Default `15.0` seconds. |

#### Observability & limits (M11)

| Variable | R/O/D | Default | Notes |
|---|---|---|---|
| `READINESS_CHECKS` | D | `database` | Comma-separated: `database`, `redis`, `gmail`, `worker`. **Production: `database,redis,gmail,worker`.** |
| `RATE_LIMIT_ENABLED` | D | `true` | Token-bucket per bearer token / IP. |
| `RATE_LIMIT_PER_MINUTE` / `RATE_LIMIT_BURST` | D | `240` / `40` | Generous for one operator + n8n. |
| `OTEL_ENABLED` | D | `false` | Distributed tracing. Requires the `otel` extra baked into the image (`pip install -e ".[otel]"`). |
| `OTEL_SERVICE_NAME` / `OTEL_EXPORTER_OTLP_ENDPOINT` | O | `aih-backend` / — | Your OTLP collector, e.g. `http://otel-collector:4318`. |

#### Frontend

| Variable | R/O/D | Default | Notes |
|---|---|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | R | `http://localhost:8000` | The **browser-reachable** API URL. In production, your API's public URL. |
| `WEB_PORT` | D | `3000` | Host port the `web` container is published on (Docker Compose only). Override if 3000 is taken by another app; also update `CORS_ORIGINS` and `GOOGLE_OAUTH_REDIRECT_URI` to match. |

#### n8n

| Variable | R/O/D | Default | Notes |
|---|---|---|---|
| `N8N_API_BASE_URL` | R (n8n) | `http://api:8000` | How n8n reaches the API **on the compose network** (no `/api/v1` suffix — the workflows add it). |
| `N8N_BASIC_AUTH_ACTIVE` / `N8N_BASIC_AUTH_USER` / `N8N_BASIC_AUTH_PASSWORD` | D | `true` / `admin` / `change-me` | **Change the password.** |
| `GENERIC_TIMEZONE` | D | `Asia/Kolkata` | Set to your timezone so `09:00` cron means your 9am. |

### Which settings can stay at defaults?

For a first run you only **must** set: `DEV_OWNER_TOKEN`, `SERVICE_TOKEN`,
`OWNER_EMAIL`, and (to send email) `TOKEN_ENCRYPTION_KEY`,
`GOOGLE_CLIENT_ID`/`SECRET`. Everything else has a working default.
`AI_OFFLINE=true` is a fine default until you're ready to spend on an LLM.

---

## 3. Initial setup

### 3a. Clone

```bash
git clone https://github.com/shourya-tiwari/AI-Internship-Hunter.git
cd AI-Internship-Hunter
```

### 3b. Generate the encryption secret

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
# copy the output into .env as TOKEN_ENCRYPTION_KEY=...
```

Also generate the two auth tokens (or pick your own long random strings):

```bash
python -c "import secrets; print('DEV_OWNER_TOKEN=' + secrets.token_urlsafe(32)); print('SERVICE_TOKEN=' + secrets.token_urlsafe(32))"
```

### 3c. Create `.env`

```bash
cp .env.example .env
$EDITOR .env
```

Minimum to fill in:

```dotenv
DEV_OWNER_TOKEN=<from step 3b>
SERVICE_TOKEN=<from step 3b>
OWNER_EMAIL=you@example.com
TOKEN_ENCRYPTION_KEY=<from step 3b>

# to send email (can be added later):
GOOGLE_CLIENT_ID=<from Google Cloud>
GOOGLE_CLIENT_SECRET=<from Google Cloud>
GMAIL_SENDING_DOMAIN=outreach.yourdomain.com

# to use a real LLM (optional):
AI_OFFLINE=false
OPENAI_API_KEY=sk-...

# n8n:
GENERIC_TIMEZONE=Europe/London
N8N_BASIC_AUTH_PASSWORD=<something better than change-me>
```

### 3d. Choose a run mode

#### Option A — Docker Compose (recommended)

`./start.ps1` / `./start.sh` do this step for you (see the callout in §1). By hand:

```bash
docker compose --env-file .env -f infra/docker-compose.yml up --build
```

**Always pass `--env-file .env`.** Compose resolves the `${VAR}` interpolation in
`infra/docker-compose.yml` against the *project directory* — the directory of the
file passed to `-f`, i.e. `infra/`, not the repo root where `.env` actually lives.
Without `--env-file .env`, every secret silently falls back to its insecure
compose-file default (`dev-owner-token`, empty `TOKEN_ENCRYPTION_KEY`, …) instead
of erroring, which is easy to miss.

This starts `db`, `redis`, runs the `migrate` one-shot (`python -m app.cli db upgrade`),
then `api`, `worker`, `beat`, `web`, and `n8n`. Migrations run automatically on
every `up`. Watch for `api` reporting healthy.

| Service | URL |
|---|---|
| API + Swagger | http://localhost:8000/api/v1/docs |
| Frontend | http://localhost:3000 (or `WEB_PORT` if you set one) |
| n8n | http://localhost:5678 |

To run detached: add `-d`. To rebuild after code changes: `--build`.

#### Option B — Local dev (backend + frontend on your machine)

Terminal 1 — Postgres + Redis via Docker:

```bash
docker compose --env-file .env -f infra/docker-compose.yml up db redis
```

Terminal 2 — backend:

```bash
cd backend
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env                  # uses localhost URLs
python -m app.cli db upgrade          # apply migrations
uvicorn app.main:app --reload         # http://localhost:8000/api/v1/docs
```

Terminal 3 — Celery worker:

```bash
cd backend && source .venv/bin/activate
celery -A app.workers.celery_app.celery_app worker -l info
```

Terminal 4 — Celery Beat (the safety-critical schedule):

```bash
cd backend && source .venv/bin/activate
celery -A app.workers.celery_app.celery_app beat -l info
```

Terminal 5 — frontend:

```bash
cd frontend
npm install
cp .env.example .env.local
npm run dev                            # http://localhost:3000
```

### 3e. Run migrations (manual — Option B only, or after a code update)

```bash
cd backend
python -m app.cli db upgrade           # to head
python -m app.cli db current           # show the applied revision
```

Under Docker the `migrate` service does this for you on every `up`.

### 3f. Configure Gmail OAuth

1. **Google Cloud Console** → create a project → **APIs & Services → Library →
   enable the Gmail API**.
2. **APIs & Services → OAuth consent screen** → User type: *Internal* (Workspace)
   → fill the app name + support email.
3. **APIs & Services → Credentials → Create credentials → OAuth client ID →
   Web application**. Add the authorised redirect URI **exactly**:
   `http://localhost:3000/settings/gmail/callback` (local) or your prod equivalent.
4. Copy the **Client ID** and **Client secret** into `.env`
   (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`), set `GOOGLE_OAUTH_REDIRECT_URI`
   to match, restart the API.
5. You connect the account **from the app** later (§4) — Settings → Gmail →
   "Connect Gmail". The app opens Google's consent screen and stores the
   encrypted token.

### 3g. Configure notification providers (optional)

Fill any of `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID`, `DISCORD_WEBHOOK_URL`,
`NOTIFY_EMAIL_TO` in `.env` and restart. Then decide routing (§7): by default
only **high-signal events** go out, to the `telegram` channel
(`settings["notifications.default_channels"]`).

### 3h. Configure AI providers (optional)

Set `AI_OFFLINE=false` and add `OPENAI_API_KEY` and/or `OPENROUTER_API_KEY`.
The per-task model map is `settings["ai.model_routing"]` (defaults to
`openai:gpt-4o` for research, `gpt-4o-mini` for lighter tasks) with
`settings["ai.model_fallback"]` to OpenRouter. Budget cap:
`settings["ai.monthly_budget_usd"]`.

### 3i. Configure n8n and import workflows

1. Open http://localhost:5678, log in with `N8N_BASIC_AUTH_USER` /
   `N8N_BASIC_AUTH_PASSWORD`.
2. **Settings → n8n API → Create an API key**, copy it.
3. Import all version-controlled workflows:

   ```bash
   N8N_URL=http://localhost:5678 N8N_API_KEY=<your key> ./infra/n8n/import-workflows.sh
   ```

   This is idempotent — a workflow whose name already exists is updated, not
   duplicated. **All workflows import inactive.**
4. In the n8n UI, **activate** the ones you want:

   | Workflow | Schedule | Does |
   |---|---|---|
   | `00 - Ping backend` | every 5 min | health check + alert |
   | `10 - Daily discovery + research` | 09:00 daily | discovery → research → contact-discovery → outreach-gen (drafts await your approval) |
   | `20 - Reply scan + follow-ups` | every 15 min | poll Gmail for replies → schedule due follow-ups |
   | `20 - Sending monitor` | every 30 min | alert if sending is paused or has failures |
   | `30 - Daily summary report` | 06:30 daily | generate the daily report |
   | `40 - Data retention purge` | 03:00 daily | the retention purge (also has a Beat fallback at 03:17) |

### 3j. Create / configure the sending domain + DNS

Follow **`docs/DELIVERABILITY.md`** in full. Summary:

- Use a **dedicated** Workspace domain (not personal Gmail, not your inbox domain).
- **SPF** TXT at the root: `v=spf1 include:_spf.google.com ~all`
- **DKIM**: Google Admin → Apps → Gmail → *Authenticate email* → generate a
  2048-bit key → publish the TXT it gives you at `google._domainkey.<domain>` →
  *Start authentication*.
- **DMARC** TXT at `_dmarc.<domain>`: start with `v=DMARC1; p=none; rua=mailto:you@<domain>`,
  tighten to `p=quarantine` then `p=reject` over 2–3 weeks.
- Verify: `dig +short TXT <domain>`, `dig +short TXT google._domainkey.<domain>`,
  `dig +short TXT _dmarc.<domain>`.
- Add the domain to **Google Postmaster Tools**.

---

## 4. First run

Do this once, in order.

1. **Start the stack** (§3d) and wait for the API to be healthy.
2. **Verify health:**

   ```bash
   curl -s http://localhost:8000/api/v1/health          # {"status":"ok"}
   curl -s -H "Authorization: Bearer $DEV_OWNER_TOKEN" \
     http://localhost:8000/api/v1/health/ready | jq
   ```

3. **Log in.** Open http://localhost:3000. In dev mode, paste your
   `DEV_OWNER_TOKEN` into the token field. (Supabase mode: email + password.)
4. **Configure your profile** — the app's left nav → nothing labelled "Profile"
   in the UI yet, so use the API or the Swagger UI (`PUT /api/v1/profile`).
   Required for outreach personalization + sending:

   ```bash
   curl -X PUT http://localhost:8000/api/v1/profile \
     -H "Authorization: Bearer $DEV_OWNER_TOKEN" -H "Content-Type: application/json" \
     -d '{
       "full_name": "Your Name",
       "headline": "Final-year CS student · ML systems",
       "summary": "…2-3 sentences the LLM can quote…",
       "github_url": "https://github.com/you",
       "linkedin_url": "https://www.linkedin.com/in/you",
       "skills": [{"name": "PyTorch"}, {"name": "distributed training"}],
       "target_roles": ["ML Engineering Intern", "Research Engineer Intern"],
       "target_locations": ["Remote", "London"],
       "from_email": "you@outreach.yourdomain.com",
       "sending_timezone": "Europe/London"
     }'
   ```

   `from_email` **must** be on `GMAIL_SENDING_DOMAIN` if that check is enabled.
5. **Upload resumes** — Resumes page (`/resumes`) or `POST /api/v1/resumes`
   (multipart: `file` ≤ 5 MB, `key` ∈ `llm/robotics/cv/nlp/backend/ml-infra/general`,
   `label`, optional `is_default`). The generator matches a resume per company by
   `key`.
6. **Configure settings** (§7) — at minimum review `sending.window`,
   `sending.daily_cap`, and confirm `sending.default_mode` is `manual`.
7. **Connect Gmail** — Settings → Gmail (`/settings/gmail`) → **Connect Gmail** →
   complete Google's consent → you're redirected back and the token is stored.
   Confirm `GET /api/v1/gmail/status` shows `connected: true` and
   `sending_domain_ok: true`.
8. **Configure notifications** (§7) — send a test:

   ```bash
   curl -X POST http://localhost:8000/api/v1/notifications:test \
     -H "Authorization: Bearer $DEV_OWNER_TOKEN" -H "Content-Type: application/json" \
     -d '{"channel": "telegram"}'
   ```

9. **Run a discovery pipeline** — Discovery page → **"Run discovery now"**, or:

   ```bash
   # from the UI's perspective this hits the API; from a shell you can also use the CLI:
   cd backend && python -m app.cli pipeline run discovery
   ```

10. **Review discovered companies** — Companies page. Filter by priority/status.
    Each has a discovery score and source.
11. **Run research** — Company detail → **Research** tab → **Generate** (or
    `python -m app.cli pipeline run research`). Costs money only if `AI_OFFLINE=false`.
12. **Discover contacts** — Company detail → **Contacts** tab → **Discover
    contacts** (`POST /companies/{id}/contacts:discover`), or
    `python -m app.cli pipeline run contact-discovery`. Only **verified** emails
    are promoted; EU/UK contacts are held for review.
13. **Generate outreach** — Company detail → **Outreach** tab → **Generate**, or
    `python -m app.cli pipeline run outreach-gen`. Produces a cold email +
    LinkedIn request + 2 follow-ups per ready company, each with a
    personalization score.
14. **Review / approve outreach** — Outreach page. Read each draft, edit if
    needed, then **Approve**. Approving a **cold email** enqueues it for sending;
    a LinkedIn request is approved but not enqueued.
15. **Test the email queue** — Send queue page (`/queue`). With one approved row:
    - confirm it shows `scheduled` with a `scheduled_for` time inside your window,
    - use **Send now** on a single low-stakes email to yourself (add yourself as a
      contact) to verify end-to-end delivery, threading, and the opt-out footer,
    - check the row moves to `sent` and a `Conversations` thread appears.
16. **Enable bulk mode only when ready** — keep `sending.default_mode = manual`
    until you've sent ~10 approved emails by hand, watched the bounce rate stay
    near zero, and completed DNS + warmup. Then set specific companies/priorities
    to bulk via `settings["sending.mode_overrides"]` (e.g.
    `{"priority:dream": "bulk"}`) or flip `sending.default_mode` to `bulk`. Use the
    queue page's **bulk-enqueue (dry run)** first to preview the schedule.

---

## 5. Normal daily usage

The n8n `10 - Daily discovery` workflow does steps 1–4 automatically at 09:00 and
leaves **drafts awaiting your approval**. Your daily loop is then:

```
(n8n, 09:00) Discovery → Research → Contacts → Outreach drafts
        │
        ▼
   YOU: Review + approve outreach        →  Outreach page
        │
        ▼
   YOU: (bulk only) bulk-enqueue          →  Send queue page
        │
        ▼
(Celery Beat, every 2 min) Dispatcher sends within window/caps/cooldown
        │
        ▼
(n8n, every 15 min) Reply scan → follow-ups
        │
        ▼
   YOU: Read replies, set "interested" on hot threads  →  Conversations page
        │
        ▼
   YOU: Skim the dashboard + daily report
```

**A realistic 15-minute daily routine:**

1. **Dashboard** (`/`) — glance at: sending paused? bounce rate? replies today?
   AI spend vs budget? Any `pipeline_failed` notification overnight?
2. **Outreach** (`/outreach`) — approve the new drafts. Edit any that read
   generic. Reject any to a company you don't actually want.
3. **Conversations** (`/conversations`) — read new replies. For a positive one,
   set the thread's sentiment to **`interested`** (this emits `interview_scheduled`
   and shows on the dashboard). Reply from Gmail directly; the app tracks it.
4. **Send queue** (`/queue`) — only if you run bulk mode: bulk-enqueue the day's
   approved batch (dry-run first). Otherwise the manual approvals from step 2 are
   already queued.
5. **Activity / Reports** (`/activity`, `/reports`) — weekly, not daily: skim the
   timeline and the latest daily report.
6. **Operations** (`/ops`) — weekly: dead-letter queue empty? no circuit breaker
   stuck open?

Follow-ups (#1 and #2) are scheduled automatically by n8n `20` and pause the
moment a genuine reply arrives.

---

## 6. Verification & troubleshooting

### Health checks

```bash
curl -s http://localhost:8000/api/v1/health                                   # liveness (public)
curl -s -H "Authorization: Bearer $DEV_OWNER_TOKEN" http://localhost:8000/api/v1/health/ready | jq
curl -s -H "Authorization: Bearer $DEV_OWNER_TOKEN" http://localhost:8000/api/v1/admin/diagnostics | jq
curl -s -H "Authorization: Bearer $DEV_OWNER_TOKEN" http://localhost:8000/api/v1/metrics          # Prometheus text
```

### Operator CLI (`backend/`, venv active or inside the `api` container)

```bash
python -m app.cli --help
python -m app.cli version
python -m app.cli db upgrade                 # apply migrations
python -m app.cli db current                 # current revision
python -m app.cli pipeline list              # runnable stages
python -m app.cli pipeline run discovery
python -m app.cli pipeline run research --company <uuid>,<uuid> --force
python -m app.cli pipeline run contact-discovery
python -m app.cli pipeline run outreach-gen
python -m app.cli pipeline run reply-scan
python -m app.cli pipeline run followups
```

> The CLI covers the six data/pipeline stages. `daily-report` and `retention` run
> via the API (`POST /api/v1/pipeline/stages/{daily-report,retention}:run`), the
> Celery Beat schedule, or n8n.

Run the CLI inside Docker:

```bash
docker compose --env-file .env -f infra/docker-compose.yml exec api python -m app.cli pipeline run discovery
```

### Docker commands

```bash
docker compose --env-file .env -f infra/docker-compose.yml ps
docker compose --env-file .env -f infra/docker-compose.yml logs -f api
docker compose --env-file .env -f infra/docker-compose.yml logs -f worker beat
docker compose --env-file .env -f infra/docker-compose.yml restart api
docker compose --env-file .env -f infra/docker-compose.yml up -d --build api worker beat
docker compose --env-file .env -f infra/docker-compose.yml down          # stop (keeps volumes)
docker compose --env-file .env -f infra/docker-compose.yml down -v       # stop + delete db/n8n data (DESTRUCTIVE)
```

### Logs — what to grep for

Structured JSON logs (`LOG_JSON=true`). Useful event names:

| Looking for | grep for |
|---|---|
| a send | `email_sent`, `email_send_failed`, `email_bounced` |
| the dispatcher | `email_dispatch_done`, `dispatch_skipped_global_pause`, `dispatch_stopped_circuit_open` |
| a stage failure | `stage_failed`, `pipeline_failed`, `task_dead_lettered` |
| notifications | `notifications_recorded`, `notifications_delivered` |
| a circuit breaker | `llm_route_circuit_open`, `dispatch_stopped_circuit_open` |
| the retention purge | `retention_purge`, `retention_beat_done` |

### n8n troubleshooting

| Symptom | Fix |
|---|---|
| Workflow run 401 / 403 | `SERVICE_TOKEN` in n8n's env ≠ the backend's. Fix both, restart n8n. |
| Workflow can't reach the API | `N8N_API_BASE_URL` must be `http://api:8000` (compose service name), not `localhost`. |
| Cron fires at the wrong hour | set `GENERIC_TIMEZONE` and restart n8n. |
| `import-workflows.sh` fails | needs `jq` + `curl` and a valid `N8N_API_KEY` (n8n → Settings → n8n API). |
| A workflow is imported but nothing runs | workflows import **inactive** — toggle them active in the UI. |

### Gmail troubleshooting

| Symptom | Fix |
|---|---|
| Connect fails with `redirect_uri_mismatch` | `GOOGLE_OAUTH_REDIRECT_URI` must **exactly** match an authorised URI on the OAuth client (scheme, host, port, path). |
| Connect fails with `409` "not on GMAIL_SENDING_DOMAIN" | the connected account's address isn't on `GMAIL_SENDING_DOMAIN`. Use a Workspace account on that domain, or clear the env var to skip the check. |
| `/gmail/status` shows `connected: false` after a while | the refresh failed — re-connect at Settings → Gmail. The Beat task `refresh_gmail_token` runs every 30 min. |
| Sends fail with an auth error | `TOKEN_ENCRYPTION_KEY` changed since you connected → the stored token can't be decrypted. Re-connect. |
| Emails send but land in spam | DNS not set / warming not done — see `docs/DELIVERABILITY.md` and Postmaster Tools. |

### Common configuration errors

| Error | Cause |
|---|---|
| API won't start, `TOKEN_ENCRYPTION_KEY` errors on Gmail routes | key missing or not a valid Fernet key (must be the exact `Fernet.generate_key()` output). |
| `DATABASE_URL` connection refused (local dev) | Postgres not running — `docker compose --env-file .env -f infra/docker-compose.yml up db redis`. |
| `DATABASE_URL` "driver" errors | wrong scheme — must be `postgresql+psycopg://`, not `postgres://`. |
| 401 on every request | wrong bearer token, or `AUTH_MODE=supabase` without Supabase env set. |
| CORS errors in the browser | add the frontend origin to `CORS_ORIGINS`. |
| Frontend can't reach the API | `NEXT_PUBLIC_API_BASE_URL` must be **browser-reachable** (`http://localhost:8000`, not `http://api:8000`). |

### Database issues

```bash
# is it migrated?
docker compose --env-file .env -f infra/docker-compose.yml exec api python -m app.cli db current
# open a psql shell
docker compose --env-file .env -f infra/docker-compose.yml exec db psql -U aih -d aih
# re-run migrations
docker compose --env-file .env -f infra/docker-compose.yml exec api python -m app.cli db upgrade
```

If migrations fail on a fresh DB, drop and recreate:
`docker compose ... down -v && docker compose ... up` (**destroys data**).

### AI / API failures

- **No key configured** → the offline provider is used; research/outreach still
  produce (templated) output. Set `AI_OFFLINE=false` + a key for real generation.
- **Budget exceeded** → `settings["ai.monthly_budget_usd"]`; AI stages pause and
  emit `sending_auto_paused`. Raise the budget via `PATCH /api/v1/settings`.
- **Provider 5xx / timeout** → retried with backoff, then failed over to the
  OpenRouter route. Persistent failure opens the `llm:<provider>` circuit breaker
  (visible on `/ops`); it half-opens automatically.
- Check spend: `GET /api/v1/analytics/ai-spend`.

### Notification failures

- **Nothing arrives** → check the channel is configured (`.env`) and routed
  (`settings["notifications.routes"]` / `default_channels`); check
  `notifications.enabled` is `true`. Send `POST /notifications:test`.
- **Rows stuck `retrying`** → the channel's circuit breaker may be open (`/ops`),
  or the webhook/token is wrong. Inspect `GET /api/v1/notifications` → `last_error`.
- **`skipped`** → the channel had no config at delivery time.
- Retry one: `POST /notifications/{id}/retry`. Re-send: `POST /notifications/{id}/resend`.

### Queue failures

- **Nothing sends** → is `settings["sending.global_paused"]` true? (bounce-rate
  guard trips it). Are you inside `sending.window`? Is the daily/hourly cap hit?
  `GET /api/v1/email-queue/status` shows all of this.
- **A row is `failed`** → `GET /api/v1/email-queue/{id}` → `last_error`; fix, then
  `POST /email-queue/{id}/retry`.
- **A row sits in `waiting_cooldown`** → company cooldown or one-per-company
  serialization; it auto-promotes. `cooldown_reason` says which.
- **Exhausted Celery task** → `/ops` dead-letter queue → **Requeue** after fixing.

---

## 7. Safety checklist — before sending real email

Verify **every** item. This is the difference between outreach and a blocklist.

- [ ] **Gmail account** — a dedicated Google Workspace account, **not** personal
      Gmail, **not** the domain you receive mail on. `GET /api/v1/gmail/status`
      shows `connected: true`.
- [ ] **Sending domain** — `GMAIL_SENDING_DOMAIN` is set, and `gmail/status`
      shows `sending_domain_ok: true`; `profile.from_email` is on that domain.
- [ ] **SPF** — `dig +short TXT <domain>` returns exactly one
      `v=spf1 include:_spf.google.com ~all`.
- [ ] **DKIM** — `dig +short TXT google._domainkey.<domain>` returns a key;
      Google Admin shows *Authenticating*.
- [ ] **DMARC** — `dig +short TXT _dmarc.<domain>` returns a `v=DMARC1` record
      (start at `p=none`, move to `quarantine`/`reject`).
- [ ] **Unsubscribe / opt-out footer** — send one test to yourself and confirm the
      body ends with a "reply STOP" line. (The dispatcher guarantees this, but
      verify once.)
- [ ] **Suppression list** — add your own alternate addresses and any
      do-not-contact addresses now: `DELETE /contacts/{id}?suppress=true` or via
      a bounce. Confirm a suppressed address is refused at enqueue.
- [ ] **Sending limits** — `settings["sending.daily_cap"]` (default 20) and
      `hourly_cap` (5) are set to volumes you're comfortable with.
- [ ] **Warmup** — `settings["sending.warmup"].enabled` is `true`
      (`start_cap: 5, step: 5, every_days: 2`). The **effective** daily cap ramps
      from 5.
- [ ] **Company cooldown** — `settings["sending.per_company_cooldown_days"]`
      (default 7) — one active outreach per company per week; siblings wait.
- [ ] **Send window** — `settings["sending.window"]` (`09:00`–`18:00` +
      timezone) matches business hours where your targets are.
- [ ] **Global emergency stop** — you know how to hit it:
      `POST /api/v1/email-queue/pause` (or set `sending.global_paused: true`), and
      `POST /email-queue/resume` to clear it.
- [ ] **Notifications** — at least one channel configured and
      `POST /notifications:test` succeeds, so you hear about `sending_auto_paused`,
      `positive_reply`, `pipeline_failed`.
- [ ] **Default mode is `manual`** — `settings["sending.default_mode"] == "manual"`.
      Only switch to bulk after 10+ hand-sent emails with a clean bounce rate.
- [ ] **You sent one real test email** end-to-end to an address you control and
      it arrived in the inbox (not spam), threaded, with the footer.

---

## 8. Development vs production

| | Local dev (Option B) | Docker "prod-like" (Option A) | Deployed (VPS / Railway) |
|---|---|---|---|
| **Start** | `uvicorn app.main:app --reload` + `celery … worker` + `celery … beat` + `npm run dev` | `docker compose --env-file .env -f infra/docker-compose.yml up --build` | `./infra/deploy.sh` |
| **DB** | Dockerised Postgres (`up db redis`), `DATABASE_URL=…@localhost` | bundled `db` service, `…@db` | **Supabase**, `DATABASE_URL` = Supabase DSN; `db` service removed |
| **Migrations** | manual: `python -m app.cli db upgrade` | automatic: the `migrate` one-shot on every `up` | `deploy.sh` runs `docker compose run --rm api python -m app.cli db upgrade` **before** rolling |
| **`.env`** | `backend/.env` + `frontend/.env.local` (localhost URLs) | root `.env` (compose service-name URLs) | root `.env` from your secret store; `ENVIRONMENT=production`, `LOG_JSON=true`, `DEBUG=false` |
| **Auth** | `AUTH_MODE=dev`, paste `DEV_OWNER_TOKEN` | same, or `supabase` | `AUTH_MODE=supabase` recommended |
| **Readiness** | `READINESS_CHECKS=database` | `database` | `database,redis,gmail,worker` |
| **Rate limiting** | on (bypassed in tests) | on | on |
| **OTel** | off | off | optional (`OTEL_ENABLED=true` + `[otel]` image) |
| **Frontend URL** | `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000` | same | your API's public URL |
| **CORS** | `http://localhost:3000` | same | your frontend's public URL |
| **Hot reload** | yes (uvicorn `--reload`, `next dev`) | no (rebuild the image) | no |
| **n8n** | run `docker compose up n8n` if you want it | included | included / managed n8n; import workflows with `import-workflows.sh` |

**Production deploy** (`docs/DEPLOYMENT.md` has the detail):

```bash
# on the host, from a clean checkout at the release tag:
cp .env.example .env   # fill from your secret store
./infra/deploy.sh      # pull → build api/worker/web → migrate (one-shot) → roll → /health gate
API_URL=https://api.yourhost ./infra/deploy.sh   # override the health-gate URL
DRY_RUN=1 ./infra/deploy.sh                      # print the steps without running them
./infra/n8n/import-workflows.sh                  # N8N_URL + N8N_API_KEY
```

`deploy.sh` rolls `api worker beat web` with `--no-deps` — it assumes `db` (Supabase),
`redis`, and `n8n` are managed separately in production.

---

## 9. Shutdown / restart / backup

### Stop

```bash
./start.ps1 -Down    # or ./start.sh --down — shortcut for the line below
docker compose --env-file .env -f infra/docker-compose.yml down          # stop all, keep data volumes
# Ctrl-C if running in the foreground
```

### Restart

```bash
./start.ps1           # or ./start.sh — safe to re-run any time
docker compose --env-file .env -f infra/docker-compose.yml up -d          # start again (re-runs migrate)
docker compose --env-file .env -f infra/docker-compose.yml restart api    # one service
docker compose --env-file .env -f infra/docker-compose.yml up -d --build api worker beat   # after a code change
```

### Restart individual services

```bash
docker compose --env-file .env -f infra/docker-compose.yml restart worker beat   # e.g. after changing the Beat schedule
docker compose --env-file .env -f infra/docker-compose.yml restart n8n           # after changing SERVICE_TOKEN / timezone
```

### Migrations

```bash
docker compose --env-file .env -f infra/docker-compose.yml exec api python -m app.cli db upgrade
docker compose --env-file .env -f infra/docker-compose.yml exec api python -m app.cli db current
# local dev: cd backend && python -m app.cli db upgrade
```

Migrations are **backwards-compatible within a release** — they run before the new
code. Roll back by checking out the previous tag and re-deploying (prefer rolling
**forward** with a fix). `docs/DEPLOYMENT.md` §"Migrations & release ordering".

### Backup / restore the database

**Self-hosted (bundled Postgres):**

```bash
# backup (custom format, off-box)
docker compose --env-file .env -f infra/docker-compose.yml exec db pg_dump -U aih -Fc aih > "aih-$(date +%F).dump"

# restore into a fresh db
docker compose --env-file .env -f infra/docker-compose.yml down -v      # wipe (DESTRUCTIVE)
docker compose --env-file .env -f infra/docker-compose.yml up -d db
cat aih-2026-09-10.dump | docker compose --env-file .env -f infra/docker-compose.yml exec -T db pg_restore -U aih -d aih --clean --if-exists
docker compose --env-file .env -f infra/docker-compose.yml up -d        # bring the rest up
```

Also back up **`RESUME_STORAGE_DIR`** (the resume files — the DB only holds the
object key) and note your `.env` in a secret store.

**Production (Supabase):** Point-in-Time Recovery on the Pro plan is your backup —
verify quarterly by restoring to a branch. See `docs/RUNBOOK.md`.

### Recover from failures

`docs/RUNBOOK.md` is the full playbook. Quick reference:

| Failure | Recovery |
|---|---|
| A stage failed / red run | `GET /pipeline/runs/{id}` → `stage_runs[].error`; re-trigger (stages are idempotent). If it exhausted retries it's in `/ops` → **Requeue**. |
| Redis wiped | transient — Beat re-enqueues the safety loops within a minute; re-trigger any lost pipeline run. |
| Sending auto-paused | fix list quality, clear `sending.global_paused`, `POST /email-queue/resume`. |
| Gmail disconnected | re-connect at Settings → Gmail. |
| Full host loss | restore Postgres + `RESUME_STORAGE_DIR`, set `.env`, `./infra/deploy.sh`, re-import n8n workflows, re-connect Gmail. RTO ~30 min. |

---

## 10. Complete first-time checklist

From zero to fully operational:

### Prerequisites
- [ ] Docker + Compose v2, Git, Python 3.12, Node 20, `jq`, `curl` installed
- [ ] A dedicated Google Workspace domain acquired (for sending)

### Clone & secrets
- [ ] `git clone` the repo, `cd` in
- [ ] Generated `TOKEN_ENCRYPTION_KEY` (`Fernet.generate_key()`)
- [ ] Generated `DEV_OWNER_TOKEN` and `SERVICE_TOKEN` (long random)
- [ ] `cp .env.example .env` and filled: `DEV_OWNER_TOKEN`, `SERVICE_TOKEN`,
      `OWNER_EMAIL`, `TOKEN_ENCRYPTION_KEY`, `GENERIC_TIMEZONE`,
      `N8N_BASIC_AUTH_PASSWORD`

### Google / Gmail
- [ ] Google Cloud project created, **Gmail API enabled**
- [ ] OAuth consent screen configured
- [ ] OAuth **Web** client created; redirect URI = `<frontend>/settings/gmail/callback`
- [ ] `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI`,
      `GMAIL_SENDING_DOMAIN` in `.env`
- [ ] SPF, DKIM, DMARC records published and verified with `dig`
- [ ] Domain added to Google Postmaster Tools

### Optional providers
- [ ] (optional) `AI_OFFLINE=false` + `OPENAI_API_KEY` / `OPENROUTER_API_KEY`
- [ ] (optional) `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID` and/or `DISCORD_WEBHOOK_URL`

### Bring it up
- [ ] `docker compose --env-file .env -f infra/docker-compose.yml up --build` — all services healthy
- [ ] `curl .../api/v1/health` returns `{"status":"ok"}`
- [ ] `.../api/v1/health/ready` returns `ready: true`
- [ ] Logged into http://localhost:3000 with `DEV_OWNER_TOKEN`

### Configure
- [ ] Profile set (`PUT /api/v1/profile`) with `from_email` on the sending domain
- [ ] At least one resume uploaded (`/resumes`)
- [ ] Reviewed `settings`: `sending.window`, `sending.daily_cap`,
      `sending.default_mode == "manual"`, `sending.warmup.enabled == true`
- [ ] Gmail connected (Settings → Gmail); `/gmail/status` → `connected: true`,
      `sending_domain_ok: true`
- [ ] Notification channel configured; `POST /notifications:test` succeeds

### n8n
- [ ] Logged into n8n (http://localhost:5678), created an API key
- [ ] `./infra/n8n/import-workflows.sh` run — 6 workflows imported
- [ ] Activated `00-ping`, `10-daily-discovery`, `20-reply-and-followups`,
      `20-sending-monitor`, `30-daily-report`, `40-retention`

### First pipeline
- [ ] Ran discovery (UI "Run discovery now" or `pipeline run discovery`)
- [ ] Reviewed discovered companies
- [ ] Ran research on a few companies
- [ ] Discovered contacts for a ready company
- [ ] Generated outreach; reviewed and edited the drafts
- [ ] Approved one cold email; confirmed it queued (`/queue`)

### Safety gate (do NOT skip — §7)
- [ ] Every item in §7 verified
- [ ] Sent **one** real test email to an address you control → arrived in inbox,
      threaded, with the opt-out footer
- [ ] Know how to hit the emergency stop (`POST /email-queue/pause`)

### Operational
- [ ] Nightly DB backup scheduled (self-hosted) or PITR confirmed (Supabase)
- [ ] `.env` stored in a secret manager
- [ ] Bookmarked: `/` dashboard, `/ops`, `/api/v1/docs`, n8n

**You are now operational.** Keep `default_mode = manual` until you've hand-sent
~10 emails with a clean bounce rate, then enable bulk per §4 step 16.
