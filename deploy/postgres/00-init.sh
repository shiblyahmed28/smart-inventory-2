#!/bin/sh
# Docker entrypoint hook: creates the app and keycloak databases. Passwords come from the environment only.
set -eu
psql -v ON_ERROR_STOP=1 -v kc_password="${KC_DB_PASSWORD:?KC_DB_PASSWORD is required}" \
  --username "$POSTGRES_USER" --dbname postgres -f /init/init.sql
