# Operations runbook

Single-operator system. Everything here is a one-person recovery procedure.

## Backups

### Database (the only stateful store that matters)

**Supabase (production):** Point-in-Time Recovery is on by the Pro plan — 7-day window, no action
needed. Verify quarterly by restoring to a branch and running `python -m app.cli db current`.

**Self-hosted Postgres:** nightly `pg_dump`, 14-day retention, off-box:

```bash
docker exec aih-pg pg_dump -U aih -Fc aih > "aih-$(date +%F).dump"
# copy to object storage / another host; verify:
pg_restore -l aih-$(date +%F).dump | head
```

### Other state

- **`oauth_tokens`** — Fernet ciphertext in Postgres; covered by the DB backup. Losing
  `TOKEN_ENCRYPTION_KEY` means re-connecting Gmail (a 2-minute OAuth flow), not data loss.
- **Resume files** — `RESUME_STORAGE_DIR` (local) or a Supabase Storage bucket. Back up the
  directory / rely on bucket versioning. The DB row keeps the object key.
- **Redis** — transient (Celery broker). No backup. A flush loses in-flight task messages;
  Beat re-enqueues the safety loops within a minute and pipeline runs can be re-triggered.
- **n8n workflows** — version-controlled in `infra/n8n/`. Re-import with
  `infra/n8n/import-workflows.sh`. n8n's own SQLite holds credentials + execution history only.

## Restore / disaster recovery

Full-loss recovery (new host):

1. Provision Docker + clone the repo at the release tag.
2. Restore Postgres from the latest dump (or point `DATABASE_URL` at the surviving Supabase project).
3. `cp` the resume directory back (or confirm the bucket is intact).
4. Set `.env` from your secret store (see rotation below).
5. `./infra/deploy.sh` — migrations are idempotent, so a restored DB at an older head self-heals.
6. `./infra/n8n/import-workflows.sh`, then re-activate workflows in the n8n UI.
7. Re-connect Gmail at `/settings/gmail` if `TOKEN_ENCRYPTION_KEY` changed.
8. Check `GET /api/v1/health/ready` and `GET /api/v1/admin/diagnostics`.

**RTO** ~30 min. **RPO** = last nightly dump (self-hosted) or ~0 (Supabase PITR).

### Partial failures

| Symptom | Action |
|---|---|
| `pipeline_failed` notification / red run in `/ops` | inspect `GET /pipeline/runs/{id}` → `stage_runs[].error`; re-trigger the stage (idempotent). If it exhausted retries it is in `dead_letter_tasks` — requeue from `/ops` once the cause is fixed. |
| Circuit breaker `open` in `/ops` or `/metrics` | the upstream (LLM / Gmail / a notification channel) is down. It half-opens automatically after the cooldown; no action unless it stays open — then check the provider's status page + credentials. |
| Sending stopped | check `settings.sending.global_paused` (bounce-rate auto-pause trips it — see `email_events` for `bounced`). Fix the list quality, clear the flag, resume. |
| Gmail `not connected` on `/health/ready` | token refresh failed; re-connect at `/settings/gmail`. |
| Dead-letter queue growing | each row has the task + args + error; requeue after fixing, or discard. Treat `dead_letter_tasks` as **sensitive** (tracebacks) — discard promptly, don't let it accumulate. |
| Retention purge failed | `40-retention` alerts; re-run `POST /pipeline/stages/retention:run` with `params.dry_run=true` first to see what it would remove. |

## Secret rotation

All secrets live in `.env` (self-hosted) or the platform's secret store. Rotate on a schedule and
after any suspected exposure.

| Secret | How | Downtime |
|---|---|---|
| `DEV_OWNER_TOKEN` / Supabase keys | change env, restart `api`; update the frontend's stored token | seconds |
| `SERVICE_TOKEN` | change env, restart `api` **and** update it in n8n's env, then re-deploy n8n | a few minutes of n8n calls 401ing |
| `TOKEN_ENCRYPTION_KEY` | generate a new Fernet key; **old ciphertext becomes unreadable** → after restart, re-connect Gmail at `/settings/gmail`. (No bulk re-encrypt tool — there is only one token row.) | one Gmail reconnect |
| `GOOGLE_CLIENT_SECRET` | rotate in Google Cloud console, update env, restart, re-connect Gmail | one Gmail reconnect |
| `OPENAI_API_KEY` / `OPENROUTER_API_KEY` | rotate at the provider, update env, restart `worker` | none (cache + fallback absorb it) |
| `TELEGRAM_BOT_TOKEN` / `DISCORD_WEBHOOK_URL` | rotate at the provider, update env, restart; send a `POST /notifications:test` | none |
| Redis / Postgres passwords | rotate at the DB, update `DATABASE_URL` / `REDIS_URL`, `./infra/deploy.sh` | brief |

After rotation: `POST /notifications:test` for each channel, trigger one `discovery:run`, and
confirm `/health/ready` is green.

## Routine checks (weekly)

- `/ops` — dead-letter queue empty, no breaker stuck open, pipeline failures ~0.
- `/` dashboard — bounce rate < threshold, reply rate sane, AI spend within budget.
- Confirm the nightly DB dump landed off-box.
- Skim the latest daily report (`/reports`).
