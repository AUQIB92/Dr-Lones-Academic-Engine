#!/bin/sh
# Backup the SaaS control plane: Postgres dump + local source files + outbox.
# Usage: ./scripts/backup.sh [backup-dir]   (default: ./backups)
# Works against the compose stack (docker exec pg_dump) — for a local SQLite
# install, DATABASE_URL=file:... just copies the .db file instead.
set -eu
cd "$(dirname "$0")/.."
OUT="${1:-./backups}"
STAMP="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$OUT"
echo "== backup -> $OUT/studio-$STAMP"

if docker ps --format '{{.Names}}' 2>/dev/null | grep -q 'local-ui-db-1'; then
  docker exec local-ui-db-1 pg_dump -U engine -d academic_engine > "$OUT/studio-$STAMP.sql"
  echo "   postgres dump: $(wc -c < "$OUT/studio-$STAMP.sql") bytes"
else
  DBFILE="${DATABASE_URL:-file:./web/prisma/studio.db}"
  DBFILE="${DBFILE#file:}"
  case "$DBFILE" in /*) ;; *) DBFILE="web/prisma/${DBFILE#./}";; esac
  if [ -f "$DBFILE" ]; then cp "$DBFILE" "$OUT/studio-$STAMP.db"; echo "   sqlite copy: $DBFILE"; else echo "   !! no db found (compose stack down and no sqlite file)"; fi
fi

# Local source files + mail outbox (S3-backed deployments: skip — objects
# are in your bucket; back the bucket up with your provider's tooling).
if [ -d web/.data/files ]; then
  tar czf "$OUT/files-$STAMP.tar.gz" -C web/.data files 2>/dev/null || true
  echo "   files archive: $(wc -c < "$OUT/files-$STAMP.tar.gz") bytes"
else
  echo "   no local files dir (S3 mode or fresh install) — skipped"
fi
echo "done: $OUT/studio-$STAMP.*"
