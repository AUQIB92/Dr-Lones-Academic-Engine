#!/bin/sh
# Restore a backup taken by scripts/backup.sh into the compose Postgres.
# Usage: ./scripts/restore.sh backups/studio-YYYYMMDD-HHMMSS.sql [target-db]
# WARNING: overwrites the target database's academic_engine data.
set -eu
cd "$(dirname "$0")/.."
DUMP="${1:?usage: restore.sh <dump.sql> [target-db]}"
TARGET="${2:-academic_engine}"
[ -f "$DUMP" ] || { echo "dump not found: $DUMP"; exit 1; }
docker ps --format '{{.Names}}' 2>/dev/null | grep -q 'local-ui-db-1' || { echo "compose db container not running"; exit 1; }
if [ "$TARGET" != "academic_engine" ]; then
  docker exec local-ui-db-1 psql -U engine -d postgres -c "DROP DATABASE IF EXISTS \"$TARGET\"" >/dev/null
  docker exec local-ui-db-1 psql -U engine -d postgres -c "CREATE DATABASE \"$TARGET\"" >/dev/null
  echo "created fresh database: $TARGET"
fi
docker exec -i local-ui-db-1 psql -U engine -d "$TARGET" -q < "$DUMP"
echo "restored $DUMP -> $TARGET"
docker exec local-ui-db-1 psql -U engine -d "$TARGET" -t -c "select count(*) || ' users, ' || (select count(*) from \"Course\") || ' courses' from \"User\";"
