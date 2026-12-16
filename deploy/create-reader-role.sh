#!/bin/sh
# Runs once when the compose Postgres volume is first created: a SELECT-only login for the dashboard API.
# Grants are applied by sql/grants.sql each time the app container runs `opsdash migrate`.
set -eu
psql -v ON_ERROR_STOP=1 -v pw="$OPSDASH_READER_PASSWORD" --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE ROLE opsdash_reader LOGIN PASSWORD :'pw';
SQL
