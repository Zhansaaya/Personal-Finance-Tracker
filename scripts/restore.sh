#!/bin/sh
# Restore a backup made by backup.sh into the main database.
# WARNING: replaces the current contents of the database.
# Usage: ./scripts/restore.sh backups/finance-YYYYmmdd-HHMMSS.dump
set -eu
if [ $# -ne 1 ] || [ ! -f "$1" ]; then
  echo "Usage: $0 <backup.dump>" >&2
  exit 1
fi
printf "This replaces all data in the database with %s. Type 'restore' to continue: " "$1"
read -r answer
[ "$answer" = "restore" ] || { echo "Cancelled."; exit 1; }
docker compose stop backend worker
docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner' < "$1"
docker compose start backend worker
echo "Restore complete."
