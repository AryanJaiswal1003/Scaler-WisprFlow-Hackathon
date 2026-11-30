#!/usr/bin/env bash
set -euo pipefail

REF="${1:-origin/main}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.oci.yml}"
STATE_FILE="${STATE_FILE:-/opt/nagarsuno/deploy-state.json}"

cd "$(dirname "$0")/.."

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

: "${NAGARSUNO_DOMAIN:?NAGARSUNO_DOMAIN is required}"

current="$(git rev-parse HEAD)"
git fetch --all --prune
target="$(git rev-parse "$REF")"

echo "current_commit=$current"
echo "target_commit=$target"

backup_out=""
if [[ -x "./ops/backup_db.sh" ]]; then
  backup_out="$(sudo ./ops/backup_db.sh | awk -F= '/^backup_file=/{print $2}')"
fi

ts="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
tmp_state="$(mktemp)"
cat >"$tmp_state" <<EOF
{"timestamp":"$ts","previous_commit":"$current","target_commit":"$target","backup_file":"$backup_out"}
EOF
sudo mv "$tmp_state" "$STATE_FILE"
sudo chmod 600 "$STATE_FILE"

git checkout --detach "$target"

sudo docker compose -f "$COMPOSE_FILE" up -d --build

echo "waiting_for_healthcheck..."
for i in $(seq 1 40); do
  if curl -fsS "https://${NAGARSUNO_DOMAIN}/health/ready" >/dev/null; then
    echo "healthcheck_ok"
    echo "deployed_commit=$(git rev-parse HEAD)"
    exit 0
  fi
  sleep 3
done

echo "healthcheck_failed_rolling_back" >&2
git checkout --detach "$current"
sudo docker compose -f "$COMPOSE_FILE" up -d --build
exit 1

