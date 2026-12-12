#!/bin/sh
# Create a compressed logical backup of the main database from the compose stack.
# Usage: ./scripts/backup.sh            -> backups/finance-YYYYmmdd-HHMMSS.dump
set -eu
mkdir -p backups
file="backups/finance-$(date +%Y%m%d-%H%M%S).dump"
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --no-owner' > "$file"
echo "Backup written to $file (contains personal financial data — store it securely)"
