#!/usr/bin/env bash
# Copy the local Postgres (Docker, port 5433) to Railway's Postgres (phase 7).
# Needs RAILWAY_DATABASE_PUBLIC_URL in .env: Railway's Postgres public TCP proxy address,
# enabled only for this copy and removed afterwards. Nothing secret is printed.
#
#   scripts/copy_database.sh
set -euo pipefail
cd "$(dirname "$0")/.."

TARGET=$(grep -E '^RAILWAY_DATABASE_PUBLIC_URL=' .env | cut -d= -f2-)
if [ -z "${TARGET}" ]; then
  echo "Set RAILWAY_DATABASE_PUBLIC_URL in .env first (Railway > postgres > Connect > public URL)." >&2
  exit 1
fi
LOCAL_CONTAINER=support-desk-postgres-1
DUMP=$(mktemp -t desk-dump).pgdump
trap 'rm -f "$DUMP"' EXIT

echo "1/3 Dumping the local database ..."
docker exec "$LOCAL_CONTAINER" pg_dump -U desk -d desk -Fc --no-owner --no-privileges > "$DUMP"
echo "    $(du -h "$DUMP" | cut -f1)"

echo "2/3 Checking Railway's Postgres version ..."
docker run --rm postgres:17.12-alpine psql "$TARGET" -Atc "show server_version" | sed 's/^/    server /'

echo "3/3 Restoring into Railway (replaces the tables there) ..."
docker run --rm -i postgres:17.12-alpine pg_restore --clean --if-exists --no-owner --no-privileges \
  -d "$TARGET" < "$DUMP"

docker run --rm postgres:17.12-alpine psql "$TARGET" -Atc \
  "select 'schemes ' || count(*) from schemes union all select 'help pages ' || count(*) from help_articles
   union all select 'reviews ' || count(*) from reviews union all select 'pulses ' || count(*) from pulses" | sed 's/^/    /'
echo "Done. Remove the Postgres public TCP proxy in Railway now; the indexer rebuilds Qdrant within 5 minutes."
