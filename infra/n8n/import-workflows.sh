#!/usr/bin/env bash
# Import every version-controlled workflow JSON into a running n8n instance (M11).
#
#   N8N_URL=http://localhost:5678 N8N_API_KEY=... ./import-workflows.sh
#
# Uses the n8n public REST API (Settings -> API -> create an API key). Idempotent:
# a workflow whose name already exists is updated in place, not duplicated.
set -euo pipefail

N8N_URL="${N8N_URL:-http://localhost:5678}"
: "${N8N_API_KEY:?set N8N_API_KEY (n8n Settings -> API)}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

auth=(-H "X-N8N-API-KEY: ${N8N_API_KEY}" -H "Content-Type: application/json")

existing="$(curl -fsS "${auth[@]}" "${N8N_URL}/api/v1/workflows?limit=250")"

for f in "${HERE}"/*.json; do
  name="$(jq -r '.name' "$f")"
  body="$(jq '{name, nodes, connections, settings}' "$f")"
  id="$(printf '%s' "$existing" | jq -r --arg n "$name" '.data[] | select(.name == $n) | .id' | head -n1)"

  if [ -n "$id" ] && [ "$id" != "null" ]; then
    echo "updating '$name' (id $id)"
    curl -fsS -X PUT "${auth[@]}" -d "$body" "${N8N_URL}/api/v1/workflows/${id}" >/dev/null
  else
    echo "creating '$name'"
    curl -fsS -X POST "${auth[@]}" -d "$body" "${N8N_URL}/api/v1/workflows" >/dev/null
  fi
done

echo "done - activate the workflows you want in the n8n UI (all import inactive)."
