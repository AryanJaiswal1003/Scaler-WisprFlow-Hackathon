#!/usr/bin/env bash
set -euo pipefail

COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.oci.yml}"
SERVICE_DB="${SERVICE_DB:-database}"
TEST_DB="${TEST_DB:-nagarsuno_restore_test}"

if [[ $# -ne 1 ]]; then
  echo "usage: $0 /path/to/backup.dump" >&2
  exit 2
fi

backup="$1"
if [[ ! -f "$backup" ]]; then
  echo "backup file not found: $backup" >&2
  exit 2
fi

cd "$(dirname "$0")/.."

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

: "${POSTGRES_USER:?POSTGRES_USER is required}"
: "${POSTGRES_PASSWORD:?POSTGRES_PASSWORD is required}"

container="$(docker compose -f "$COMPOSE_FILE" ps -q "$SERVICE_DB")"
if [[ -z "${container}" ]]; then
  echo "database container not found (service=$SERVICE_DB)" >&2
  exit 1
fi

echo "restoring_into_db=$TEST_DB"

present="$(docker exec -e PGPASSWORD="$POSTGRES_PASSWORD" "$container" psql -U "$POSTGRES_USER" -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='${TEST_DB}'" || true)"
if [[ "${present//[[:space:]]/}" != "1" ]]; then
  docker exec -e PGPASSWORD="$POSTGRES_PASSWORD" "$container" createdb -U "$POSTGRES_USER" "$TEST_DB"
fi

docker exec -e PGPASSWORD="$POSTGRES_PASSWORD" -i "$container" \
  pg_restore -U "$POSTGRES_USER" -d "$TEST_DB" --clean --if-exists --no-owner --no-privileges <"$backup"

docker exec -e PGPASSWORD="$POSTGRES_PASSWORD" "$container" \
  psql -U "$POSTGRES_USER" -d "$TEST_DB" -c "select count(*) as users from users; select count(*) as evidence_assets from evidence_assets; select count(*) as cases from citizen_cases;"

