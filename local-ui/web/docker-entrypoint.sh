#!/bin/sh
set -eu
# Sync the Postgres schema, then serve. (Local installs use SQLite via
# `npm start` in local-ui/ instead — see .env.example.)
npx prisma db push --skip-generate
exec npx next start -H 0.0.0.0 -p 4310
