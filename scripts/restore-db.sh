#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.yml}"
ENV_FILE="${ENV_FILE:-.env}"
COMPOSE=(docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE")

if [[ $# -ne 1 ]]; then
  echo "Usage: $0 path/to/urbanflow-backup.dump" >&2
  exit 2
fi

BACKUP_FILE="$(realpath "$1")"
if [[ ! -f "$BACKUP_FILE" || ! -s "$BACKUP_FILE" ]]; then
  echo "Backup file does not exist or is empty: $BACKUP_FILE" >&2
  exit 2
fi

if [[ -f "$BACKUP_FILE.sha256" ]]; then
  (cd "$(dirname "$BACKUP_FILE")" && sha256sum -c "$(basename "$BACKUP_FILE").sha256")
fi

echo "WARNING: this replaces data in the configured UrbanFlow database."
read -r -p "Type RESTORE to continue: " CONFIRM
if [[ "$CONFIRM" != "RESTORE" ]]; then
  echo "Restore cancelled."
  exit 1
fi

"${COMPOSE[@]}" stop api vision-worker dashboard
restart_services() {
  "${COMPOSE[@]}" start api vision-worker dashboard >/dev/null 2>&1 || true
}
trap restart_services EXIT

"${COMPOSE[@]}" exec -T db sh -c 'pg_restore --clean --if-exists --no-owner --no-privileges -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$BACKUP_FILE"

restart_services
trap - EXIT
echo "Database restore completed. Review service logs and verify application data."
