#!/usr/bin/env bash
set -euo pipefail

COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.oci.yml}"
SERVICE_DB="${SERVICE_DB:-database}"
BACKUP_DIR="${BACKUP_DIR:-/opt/nagarsuno/backups}"
RETENTION_COUNT="${RETENTION_COUNT:-14}"

cd "$(dirname "$0")/.."

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

: "${POSTGRES_DB:?POSTGRES_DB is required}"
: "${POSTGRES_USER:?POSTGRES_USER is required}"
: "${POSTGRES_PASSWORD:?POSTGRES_PASSWORD is required}"

container="$(docker compose -f "$COMPOSE_FILE" ps -q "$SERVICE_DB")"
if [[ -z "${container}" ]]; then
  echo "database container not found (service=$SERVICE_DB)" >&2
  exit 1
fi

commit="unknown"
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  commit="$(git rev-parse --short HEAD 2>/dev/null || echo unknown)"
fi

ts="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

out="$BACKUP_DIR/${ts}-${commit}.dump"
sha="$out.sha256"

umask 077
docker exec -e PGPASSWORD="$POSTGRES_PASSWORD" "$container" \
  pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc >"$out"

sha256sum "$out" >"$sha"

echo "backup_file=$out"
echo "sha256_file=$sha"

# Rotate: keep newest N backups.
mapfile -t backups < <(ls -1t "$BACKUP_DIR"/*.dump 2>/dev/null || true)
if (( ${#backups[@]} > RETENTION_COUNT )); then
  for f in "${backups[@]:RETENTION_COUNT}"; do
    rm -f -- "$f" "$f.sha256" || true
  done
fi

