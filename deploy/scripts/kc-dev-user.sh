#!/usr/bin/env bash
# Create (or reset the password of) a DEV user in the local Keycloak realm. Dev only: demo users come from seed_demo.
# Usage: KC_DEV_PASSWORD='...' deploy/scripts/kc-dev-user.sh <username> <email>
set -euo pipefail
user="${1:?username}"; email="${2:?email}"
: "${KC_DEV_PASSWORD:?set KC_DEV_PASSWORD (min 10 chars, upper, lower, digit; not the username)}"
kc() { docker compose exec -T -e KC_DEV_PASSWORD keycloak /opt/keycloak/bin/kcadm.sh "$@"; }
docker compose exec -T keycloak sh -c '/opt/keycloak/bin/kcadm.sh config credentials --server http://localhost:8080/auth --realm master --user "$KC_BOOTSTRAP_ADMIN_USERNAME" --password "$KC_BOOTSTRAP_ADMIN_PASSWORD"' >/dev/null
if [ -z "$(kc get users -r smart-inventory -q "username=$user" --fields id --format csv --noquotes)" ]; then
  kc create users -r smart-inventory -s "username=$user" -s "email=$email" -s emailVerified=true -s enabled=true \
     -s firstName=Dev -s lastName="${user^}" >/dev/null
fi
docker compose exec -T -e KC_DEV_PASSWORD keycloak sh -c "/opt/keycloak/bin/kcadm.sh set-password -r smart-inventory --username '$user' --new-password \"\$KC_DEV_PASSWORD\""
echo "dev user '$user' ready"
