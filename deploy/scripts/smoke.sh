#!/usr/bin/env bash
# Is the deployment answering as it should? Usage: deploy/scripts/smoke.sh <public URL> (from anywhere).
# Reads only; needs curl. With LEDGER=1, run from the repository root, it also verifies the ledger.
set -uo pipefail
base=${1:?usage: smoke.sh <public URL, e.g. http://localhost:8088>}
base=${base%/}
failed=0
check() { # name, expected status, path
    got=$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$base$3")
    if [ "$got" = "$2" ]; then echo "ok    $1"; else echo "FAIL  $1: $got, expected $2"; failed=1; fi
}
has() { # name, path, pattern in the headers or body
    if curl -s -i --max-time 20 "$base$2" | grep -qi -- "$3"; then echo "ok    $1"; else echo "FAIL  $1"; failed=1; fi
}
check "nginx" 200 /nginx-health
check "backend is alive" 200 /api/health/live
check "database and redis" 200 /api/health/ready
check "the app" 200 /
check "identity server" 200 /auth/realms/smart-inventory/.well-known/openid-configuration
check "the API needs a sign-in" 401 /api/v1/me/
check "no API documentation" 404 /api/schema/
has "issuer is the public address" /auth/realms/smart-inventory/.well-known/openid-configuration "\"issuer\":\"$base/auth/realms/smart-inventory\""
has "content security policy" / '^content-security-policy:'
has "transport security" / '^strict-transport-security:'
has "no sniffing" / '^x-content-type-options: nosniff'
if [ "${LEDGER:-}" = 1 ]; then
    COMPOSE=${COMPOSE:-docker compose -f docker-compose.yml -f docker-compose.prod.yml}
    if $COMPOSE exec -T backend python manage.py ledger_verify; then echo "ok    ledger"; else echo "FAIL  ledger"; failed=1; fi
fi
exit $failed
