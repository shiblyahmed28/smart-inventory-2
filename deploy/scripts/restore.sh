#!/usr/bin/env bash
# Replace both databases and the attachment files with a backup. EVERYTHING THERE NOW IS LOST.
# Usage: deploy/scripts/restore.sh backups/<time> --yes   (from the repository root; .env must have the same
# FIELD_ENCRYPTION_KEY as when the backup was taken).
set -euo pipefail
cd "$(dirname "$0")/../.."
COMPOSE=${COMPOSE:-docker compose -f docker-compose.yml -f docker-compose.prod.yml}
source_dir=${1:?usage: restore.sh <backup directory> --yes}
[ "${2:-}" = "--yes" ] || { echo "This replaces all data. Add --yes to go on." >&2; exit 1; }
(cd "$source_dir" && sha256sum -c SHA256SUMS)
$COMPOSE up -d --wait postgres redis
$COMPOSE stop nginx backend worker beat keycloak
for database in smart_inventory keycloak; do
    owner=keycloak
    [ "$database" = keycloak ] || owner='$POSTGRES_USER'
    $COMPOSE exec -T postgres sh -c "
        dropdb -U \"\$POSTGRES_USER\" --force --if-exists $database &&
        createdb -U \"\$POSTGRES_USER\" -O \"$owner\" $database &&
        pg_restore -U \"\$POSTGRES_USER\" -d $database --exit-on-error" <"$source_dir/$database.dump"
done
$COMPOSE run --rm -T --no-deps backend sh -c 'find /app/var/attachments -mindepth 1 -delete; tar -C /app/var/attachments -xzf -' \
    <"$source_dir/attachments.tar.gz"
$COMPOSE exec -T redis redis-cli flushall >/dev/null  # cached scopes belong to the old data
$COMPOSE up -d --wait
echo "restored from $source_dir"
