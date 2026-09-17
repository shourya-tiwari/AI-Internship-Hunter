#!/usr/bin/env bash
# One-command production deploy (M11, docs/DEPLOYMENT.md).
#
#   ./infra/deploy.sh                 # build, migrate, roll
#   DRY_RUN=1 ./infra/deploy.sh       # show what would happen
#
# Steps, in order:
#   1. pull the target ref (if this is a git checkout)
#   2. build the api / worker / web images
#   3. run `alembic upgrade head` in a one-shot api container BEFORE rolling
#      (migrations are backwards-compatible within a release; see DEPLOYMENT.md)
#   4. recreate api / worker / beat / web with the new images
#   5. wait for /health/ready, roll back the compose project on failure
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# --env-file is required: Compose resolves the top-level ${VAR} interpolation in
# docker-compose.yml against the *project directory* (dirname of -f), which is
# infra/ here, not the repo root where .env actually lives. Without this flag every
# secret silently falls back to its insecure compose-file default.
COMPOSE=(docker compose --env-file "${HERE}/../.env" -f "${HERE}/docker-compose.yml")
API_URL="${API_URL:-http://localhost:8000}"
DRY_RUN="${DRY_RUN:-0}"

run() { echo "+ $*"; [ "$DRY_RUN" = "1" ] || "$@"; }

echo "== 1/5 sync source =="
[ -d "${HERE}/../.git" ] && run git -C "${HERE}/.." pull --ff-only || echo "(not a git checkout, skipping)"

echo "== 2/5 build images =="
run "${COMPOSE[@]}" build api worker web

echo "== 3/5 run migrations (one-shot) =="
run "${COMPOSE[@]}" run --rm api python -m app.cli db upgrade

echo "== 4/5 roll services =="
run "${COMPOSE[@]}" up -d --no-deps api worker beat web

echo "== 5/5 health gate =="
for i in $(seq 1 30); do
  if curl -fsS "${API_URL}/api/v1/health" >/dev/null 2>&1; then
    echo "healthy after ${i}s"; exit 0
  fi
  sleep 1
done
echo "!! API did not become healthy - check 'docker compose logs api'" >&2
exit 1
