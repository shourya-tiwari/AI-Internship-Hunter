#!/usr/bin/env bash
# One-command launcher for AI Internship Hunter (Mac / Linux / WSL / Git Bash).
#
# What it does:
#   1. Checks Docker is installed and running.
#   2. Creates .env from .env.example on first run and auto-generates the three
#      required secrets (DEV_OWNER_TOKEN, SERVICE_TOKEN, TOKEN_ENCRYPTION_KEY)
#      so you don't have to. Everything else (Gmail/OpenAI/Telegram keys) stays
#      blank until you add it — the app runs fully without them.
#   3. Runs `docker compose up --build -d` for the whole stack.
#   4. Polls the API health endpoint until ready and prints the URLs + login token.
#
# Usage:
#   ./start.sh              # build + start everything, detached
#   ./start.sh --foreground # start everything, logs stream here (Ctrl+C stops)
#   ./start.sh --down       # stop everything (keeps data)
#   ./start.sh --logs       # tail logs of a running stack
#   ./start.sh --reset      # stop AND delete all data volumes (DESTRUCTIVE)

set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
compose="$root/infra/docker-compose.yml"
env_file="$root/.env"
env_example="$root/.env.example"

step() { printf "\n\033[36m==> %s\033[0m\n" "$1"; }
ok()   { printf "    \033[32m%s\033[0m\n" "$1"; }
warn() { printf "    \033[33m%s\033[0m\n" "$1"; }

urlsafe_token() {
    # 32 random bytes, base64url, no padding
    openssl rand -base64 32 | tr '+/' '-_' | tr -d '=\n'
}

fernet_key() {
    # Fernet: 32 raw bytes, urlsafe-base64-encoded (keeps the '=' padding)
    openssl rand -base64 32 | tr '+/' '-_'
}

case "${1:-}" in
    --down|--reset|--logs)
        if [ ! -f "$env_file" ]; then
            warn "No .env found yet - nothing is running. Run ./start.sh first."
            exit 1
        fi
        ;;
esac

case "${1:-}" in
    --down)
        step "Stopping the stack (data volumes kept)"
        docker compose --env-file "$env_file" -f "$compose" down
        exit $?
        ;;
    --reset)
        warn "This deletes the database and n8n workflow data. Ctrl+C now to cancel."
        sleep 5
        step "Stopping the stack and deleting volumes"
        docker compose --env-file "$env_file" -f "$compose" down -v
        exit $?
        ;;
    --logs)
        docker compose --env-file "$env_file" -f "$compose" logs -f
        exit $?
        ;;
esac

step "Checking Docker"
if ! command -v docker >/dev/null 2>&1; then
    warn "Docker is not installed or not on PATH."
    warn "Install Docker Desktop: https://www.docker.com/products/docker-desktop/"
    exit 1
fi
if ! docker info >/dev/null 2>&1; then
    warn "Docker daemon isn't running. Start Docker Desktop / the Docker service, then re-run this script."
    exit 1
fi
ok "Docker is running."

step "Checking .env"
show_token=""
if [ ! -f "$env_file" ]; then
    cp "$env_example" "$env_file"
    ok "Created .env from .env.example."

    dev_owner_token="$(urlsafe_token)"
    service_token="$(urlsafe_token)"
    token_encryption_key="$(fernet_key)"

    tmp="$(mktemp)"
    sed \
        -e "s|^DEV_OWNER_TOKEN=.*|DEV_OWNER_TOKEN=${dev_owner_token}|" \
        -e "s|^SERVICE_TOKEN=.*|SERVICE_TOKEN=${service_token}|" \
        -e "s|^TOKEN_ENCRYPTION_KEY=.*|TOKEN_ENCRYPTION_KEY=${token_encryption_key}|" \
        "$env_file" > "$tmp"
    mv "$tmp" "$env_file"

    ok "Auto-generated DEV_OWNER_TOKEN, SERVICE_TOKEN, TOKEN_ENCRYPTION_KEY."
    warn "Gmail/OpenAI/Telegram/Discord keys are still blank in .env — the app runs"
    warn "fine without them (offline AI, no sending) until you add them. See QUICKSTART.md."
    show_token="$dev_owner_token"
else
    ok ".env already exists — leaving it as-is."
    show_token="$(grep '^DEV_OWNER_TOKEN=' "$env_file" | cut -d= -f2-)"
fi

web_port="$(grep '^WEB_PORT=' "$env_file" | cut -d= -f2-)"
web_port="${web_port:-3000}"

step "Building and starting the stack (first run can take a few minutes)"
compose_failed=false
if [ "${1:-}" = "--foreground" ]; then
    docker compose --env-file "$env_file" -f "$compose" up --build
    exit $?
else
    if ! docker compose --env-file "$env_file" -f "$compose" up --build -d; then
        compose_failed=true
    fi
fi

step "Waiting for the API to become healthy"
healthy=false
for _ in $(seq 1 60); do
    if curl -sf "http://localhost:8000/api/v1/health" >/dev/null 2>&1; then
        healthy=true
        break
    fi
    sleep 3
done

if [ "$healthy" = true ]; then
    ok "API is healthy."
else
    warn "API didn't report healthy within ~3 minutes. Check logs: ./start.sh --logs"
fi

if [ "$compose_failed" = true ]; then
    warn "One or more containers failed to start (often a port already in use)."
    warn "Check: docker compose -f infra/docker-compose.yml ps"
fi

step "Stack is up"
echo "  Frontend      http://localhost:${web_port}"
echo "  API + docs    http://localhost:8000/api/v1/docs"
echo "  n8n           http://localhost:5678"
if [ -n "$show_token" ]; then
    echo
    echo "  Log in at http://localhost:${web_port} with this token:"
    printf "  \033[32m%s\033[0m\n" "$show_token"
fi
echo
echo "  Stop:    ./start.sh --down"
echo "  Logs:    ./start.sh --logs"
echo "  Next steps + API keys: see QUICKSTART.md"
