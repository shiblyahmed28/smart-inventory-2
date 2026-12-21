# Deployment: Smart Inventory

Development happens on the developer desktop in Docker, then deploys to a VM with Docker Compose behind Nginx.
Built up in sub-phases 0.1 (dev stack), 8.7 (demo VM), 14.3 (operations) and 14.4 (client production).

## Environments
| Env | Where | Email | Keycloak | Data |
|---|---|---|---|---|
| dev | Developer desktop (Docker Desktop + WSL2, or Linux) | Mailpit catches all mail | container, dev realm imported from `deploy/keycloak/` | `seed_demo` |
| demo | Spectrum demo VM behind its existing Nginx, own sub-domain — TBD (Q1) | real SMTP (app password only in the VM's `.env`) | container, demo realm | `seed_demo` |
| prod | Client server/VM (may be air-gapped) | client SMTP | container or client Keycloak, optional AD/LDAP | client data |

## A. Localhost

### Prerequisites
Docker + Docker Compose, Git, `make`. Optional for running tools outside Docker: Python 3.13, Node 26 LTS, pnpm.

### Steps
```bash
git clone <repo-url> smart-inventory && cd smart-inventory
cp .env.example .env            # fill FIELD_ENCRYPTION_KEY, KC_BOOTSTRAP_ADMIN_PASSWORD, KEYCLOAK_ADMIN_CLIENT_SECRET
make up                         # docker compose up -d --build
make migrate
make seed                       # python manage.py seed_demo
```
| Service | URL |
|---------|-----|
| App (nginx: frontend + /api + /auth) | http://localhost:8080 |
| API docs (dev only) | http://localhost:8080/api/docs/ |
| Django admin (read-mostly) | http://localhost:8080/admin/ |
| Keycloak admin console (dev only) | http://localhost:8081 |
| Mailpit | http://localhost:8025 |
| Vite dev server (hot reload, optional) | http://localhost:5173 |

Ports bound to `127.0.0.1` only. Postgres 5432 is not published except in dev (`127.0.0.1:5432`).
If a port is already taken on your machine, set `NGINX_HOST_PORT`, `KEYCLOAK_HOST_PORT`, `MAILPIT_HOST_PORT` or `POSTGRES_HOST_PORT` in `.env` (D-026). Compose refuses to start until `POSTGRES_USER`, `POSTGRES_PASSWORD`, `KC_DB_PASSWORD`, `KC_BOOTSTRAP_ADMIN_USERNAME`, `KC_BOOTSTRAP_ADMIN_PASSWORD` and `KEYCLOAK_ADMIN_CLIENT_SECRET` are set. To delete the volumes use `make down v=-v` (`make down -v` is read by make itself and does nothing). `make up` waits for every service to be healthy (about 90 s).

### Demo data: seed and reset (built in 0.5)
```bash
make seed                                   # = manage.py seed_demo (profile demo). Safe to repeat: nothing is duplicated.
make seed a="--reset"                       # clear seeded business data, then seed again (refused unless DEBUG is true); demo users in Keycloak are kept
make seed a="--profile test|large"          # other profiles; --only <name> runs one seeder
make down v=-v && make up migrate seed      # start from an empty database (also wipes the Keycloak realm; it re-imports)
```
`seed_demo` creates the demo users in Keycloak through the Admin API (`si-admin` service account; adapter `keycloak_admin=http`
in the dev compose file, `mock` elsewhere). Existing users are left as they are (the realm keeps a password history).
Outside development (`DEBUG` off) the demo password must come from `SEED_DEMO_PASSWORD`; the published one is used only in dev.

### Background jobs (built in 0.5)
`worker` runs `celery -A config worker`; `beat` runs `celery -A config beat` with the schedule in `config/settings/base.py`
(times in Asia/Dhaka: nightly 03:15 purge of expired idempotency keys). Health: worker = `celery inspect ping`, beat = its pid file.
Code changes need `docker compose restart worker beat` (they do not auto-reload). Logs: `make logs s=worker`.
Try a task: `docker compose exec backend celery -A config call common.purge_idempotency_keys`.

## Compose services
`postgres` (18, volume `pgdata`) · `redis` (7) · `keycloak` (26.x, own database `keycloak` on the same server,
realm imported on first start; prod `start --optimized`) · `backend` (gunicorn) · `worker` (celery) · `beat` ·
`frontend` (build stage → static files) · `nginx` · `mailpit` (profile `dev`) · `clamav` (profile `scan`, optional,
14.2) · `ollama` (profile `ai`, phase 15) · Image tags pinned; no `latest`.

## B. VM (demo and production)

### Target
| Item | Value |
|------|-------|
| VM | TBD (Q1) — demo VM already runs Nginx for the Spectrum demo site |
| OS | Ubuntu 24.04 LTS |
| Domain | TBD (Q1), e.g. `inventory.<demo-domain>` |
| Path | `/opt/smart-inventory` |
| Bound port | app nginx on `127.0.0.1:8088` (host Nginx proxies to it) |
| Sizing (prod, 5 years at 5M movements/year) | 8 vCPU, 32 GB RAM, 500 GB SSD incl. backups |

### First deploy
`docker-compose.prod.yml` (8.7) goes on top of the base file: production images without source mounts or dev tools,
`start --optimized` Keycloak, restart policies, memory and CPU limits, one `attachments` volume for backend and
worker, only nginx published (on `127.0.0.1:${APP_PORT:-8088}`), security headers (`deploy/nginx/prod.conf`).
```bash
ssh <user>@<vm>
sudo mkdir -p /opt/smart-inventory && sudo chown $USER /opt/smart-inventory
git clone <repo-url> /opt/smart-inventory && cd /opt/smart-inventory
git checkout v1.0.0
cp .env.example .env    # generated secrets (DJANGO_SECRET_KEY, FIELD_ENCRYPTION_KEY, database and Keycloak passwords),
                        # APP_HOSTNAME=<domain>, APP_PUBLIC_URL=https://<domain>, EMAIL_HOST and the SMTP login,
                        # SEED_DEMO_PASSWORD (demo server only)
export COMPOSE="docker compose -f docker-compose.yml -f docker-compose.prod.yml"
$COMPOSE up -d --build --wait
$COMPOSE exec backend python manage.py migrate
$COMPOSE exec backend python manage.py seed_demo --profile demo      # demo only; never on client production
LEDGER=1 ./deploy/scripts/smoke.sh https://<domain>
```
`APP_PUBLIC_URL` must be the address people open: it is the token issuer, the realm's redirect address and the link
in e-mails. The realm is imported on the **first** start only; change the address later in the Keycloak console.
The production overlay replaces the developers' localhost redirect addresses in the realm file with this address. A
realm imported by an earlier overlay keeps them: remove them from the `si-web` client in the Keycloak console.
The same files run locally with `APP_HOSTNAME=localhost APP_PUBLIC_URL=http://localhost:8088` and
`EMAIL_HOST=mailpit EMAIL_PORT=1025` (add `--profile dev` for Mailpit, `-p <name>` to keep dev data apart).

**VM deployment: waiting for the VM address, SSH access and sub-domain (REQUIREMENTS Q1).**

### Host Nginx (reverse proxy to the app's own nginx)
```nginx
server {
    listen 80;
    server_name <domain>;
    client_max_body_size 25m;
    location / {
        proxy_pass http://127.0.0.1:8088;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}
```
`sudo nginx -t && sudo systemctl reload nginx`, then `sudo certbot --nginx -d <domain>`. Keycloak is served under
`/auth/` on the same host name (no CORS, cookies same-site).

### Checking the ledger (5.2)
`make ledger-verify` (or `python manage.py ledger_verify`) compares every balance, valuation pool and FIFO layer with the movements and exits
with code 1 and one line per difference. It only reads. Run it after a restore and after an upgrade.

### Database roles and the ledger (built in 5.1, D-055)
Triggers refuse UPDATE and DELETE on the ledger and the audit log, but not `TRUNCATE` (Django's own test flush needs it),
so production withholds that privilege from the role the application connects as:
1. Run migrations as the **owner** role; let the app (`backend`, `worker`, `beat`) connect as a second, non-owner role with
   `SELECT, INSERT, UPDATE, DELETE` on the tables and `USAGE` on the sequences (`DATABASE_URL`).
2. After every `migrate`, run `python manage.py harden_privileges --role <app role>` as the owner. It revokes `TRUNCATE`
   on `audit_auditlog`, `inventory_inventorymovement`, `inventory_inventorytransaction`, `inventory_transactionline`,
   and `UPDATE`, `DELETE` on the first two. Running it again is harmless.
The dev and CI stacks connect as the superuser, so the privilege check is covered by `test_harden_privileges.py` (a
throwaway role), not by the dev database.

### Update an existing deploy
```bash
cd /opt/smart-inventory
./deploy/scripts/backup.sh                    # ALWAYS before migrating (pg_dump + files + realm export)
git fetch --tags && git checkout <tag>
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
docker compose exec backend python manage.py migrate
./deploy/scripts/smoke.sh https://<domain>
```
After an upgrade, `docker compose exec backend python manage.py sync_notification_rules` gives existing organizations
the default rule of newly added notification events (rules they have are left alone).

New permission codes (for example `inventory.pool.move`, CR-101) need `docker compose exec backend python manage.py sync_permissions`.
It fills the permission table only: the standard roles of an existing organization get the new codes from `seed_demo --only rbac`
in the demo; elsewhere a super admin adds them to the roles (open point in `TODO.md`).

From 14.3 this is wrapped in `make upgrade` (backup → images → migrate → smoke → rollback instructions).

### Roll back
Check out the previous tag and rebuild. If a migration broke data, restore the latest backup with
`./deploy/scripts/restore.sh <file>`.

### Backup and restore (8.7)
```bash
./deploy/scripts/backup.sh                       # backups/<time>/: both databases, attachments, checksums
./deploy/scripts/restore.sh backups/<time> --yes # REPLACES all data; same FIELD_ENCRYPTION_KEY needed
LEDGER=1 ./deploy/scripts/smoke.sh <public URL>
```
`.env` is not in the backup: keep a copy of it (above all `FIELD_ENCRYPTION_KEY`) somewhere safe. Restored into a
second, empty stack on 2026-12-19: smoke test and ledger check passed.

### Scheduled backups (14.3)
Nightly `pg_dump -Fc` + files volume + Keycloak realm export, encrypted, retention 14 daily / 8 weekly / 12 monthly,
copied off-host. Restore drill documented and timed.

### Air-gapped servers (14.3)
`deploy/scripts/offline-bundle.sh` saves all images with checksums; the server loads them with `docker load`.

## Environment variables
| Variable | Purpose | Example |
|----------|---------|---------|
| DJANGO_SETTINGS_MODULE | settings module | `config.settings.dev` / `config.settings.prod` |
| DJANGO_SECRET_KEY | Django secret | random 50+ chars |
| DJANGO_DEBUG | debug flag | `false` in prod |
| ALLOWED_HOSTS, CSRF_TRUSTED_ORIGINS | host names | `inventory.example.com` |
| TIME_ZONE | display/business time zone | `Asia/Dhaka` |
| FIELD_ENCRYPTION_KEY | Fernet key(s) for DB secrets | generated; comma list for rotation |
| POSTGRES_DB / POSTGRES_USER / POSTGRES_PASSWORD, DATABASE_URL | database | see `.env.example` |
| REDIS_URL | broker + cache (the RBAC scope cache and its version live here since 1.3: if Redis is flushed the scopes are simply recomputed) | `redis://redis:6379/0` |
| APP_HOSTNAME, APP_PUBLIC_URL, APP_PORT | production: public host name, public URL, local port of the app nginx (8088) | `inventory.example.com`, `https://inventory.example.com`, `8088` |
| KEYCLOAK_URL, KEYCLOAK_PUBLIC_URL, KEYCLOAK_REALM | identity server | `http://keycloak:8080`, `https://<domain>/auth`, `smart-inventory` |
| KEYCLOAK_FRONTEND_CLIENT_ID / KEYCLOAK_API_AUDIENCE | SPA client / token audience | `si-web` / `si-api` |
| KEYCLOAK_ADMIN_CLIENT_ID / _SECRET | service account for the Admin API | `si-admin` / generated |
| KC_BOOTSTRAP_ADMIN_USERNAME / _PASSWORD, KC_DB_PASSWORD | Keycloak bootstrap | generated |
| EMAIL_HOST, EMAIL_PORT, EMAIL_USE_TLS, EMAIL_HOST_USER, EMAIL_HOST_PASSWORD, DEFAULT_FROM_EMAIL | SMTP fallback (Master Settings value wins) | Mailpit in dev; app password only in `.env` |
| NGINX_HOST_PORT, KEYCLOAK_HOST_PORT, MAILPIT_HOST_PORT, POSTGRES_HOST_PORT | optional host port overrides (dev) | `8080`, `8081`, `8025`, `5432` |
| SENTRY_DSN | optional error tracking | empty for air-gapped |
| SMS_ADAPTER | `mock` or a gateway adapter | `mock` (production refuses it: set `http`) |
| KEYCLOAK_ADMIN_ADAPTER | `mock` or `http` (Admin API; compose sets `http` in dev) | `mock` |
| SEED_DEMO_PASSWORD | password of demo users when `DEBUG` is off (required then) | unset |
| EMAIL_ADAPTER | `smtp` or `mock` (in memory, tests): how notification e-mails leave (2.3) | `smtp` |
| ADMIN_NOTIFICATION_EMAIL | address added as BCC to system notification e-mails; empty = no copy (2.3, D-014) | empty |
| KEYCLOAK_EVENTS_ADAPTER | `mock` or `http`: where login history is read from (2.1) | value of `KEYCLOAK_ADMIN_ADAPTER` |
| LABEL_PRINTER_ADAPTER | `file` (PDF / ZPL download) or `mock` (tests): how labels come out (7.1). The backend image installs Pango for WeasyPrint | `file` |
| FILE_STORAGE_ADAPTER | `local` or `mock` (in memory, tests): where attachment bytes live (2.1) | `local` |
| ATTACHMENTS_ROOT | directory of the `local` attachment storage; must be on a persistent volume in production (2.1) | `backend/var/attachments` |
| GEOIP_DB_PATH | optional GeoLite2 City `.mmdb` file for country/city in the login history (2.1) | `backend/var/geoip/GeoLite2-City.mmdb` |
| EMAIL_BACKEND, MAILPIT_API_URL | optional: other mail backend; Mailpit API for the email test | SMTP; `http://mailpit:8025` |
| OLLAMA_URL, AI_MODEL | phase 15 only | `http://ollama:11434` |

## Frontend (built in 0.4)
- Image: `frontend/Dockerfile` builds with Node 26 + pnpm and serves the static files with nginx; the app nginx sends `/` to it, `/api/` to the backend and `/auth/` to Keycloak, so the SPA is same-origin (no CORS).
- Dev with hot reload: `cd frontend && pnpm dev` (http://localhost:5173, proxies `/api` and `/auth` to `VITE_DEV_PROXY`, default http://localhost:8080). The realm accepts `http://localhost:5173/*`.
- End-to-end tests: create a Keycloak test user (`KC_DEV_PASSWORD=... deploy/scripts/kc-dev-user.sh <user> <email>`), then
  `E2E_BASE_URL=http://localhost:<NGINX_HOST_PORT> E2E_USER=<user> E2E_PASSWORD=<password> make e2e`. Screenshots of the four themes in English and Bangla land in `frontend/test-results/`.

## Keycloak (built in 0.3)
- Image: `deploy/keycloak/Dockerfile` (Keycloak 26.8.2 + the pinned email-OTP jar, SHA-256 verified at build + the `spectrum` login theme). Served under `/auth/` through nginx.
- Realm `smart-inventory` is imported from `deploy/keycloak/realm-export.json` on the **first start of an empty Keycloak database** (`--import-realm`, strategy IGNORE_EXISTING). Changing the file later does nothing for an existing realm: edit it in the console and re-export, or `make down v=-v` in dev.
- `${...}` placeholders in the export are filled from the container environment: `KEYCLOAK_ADMIN_CLIENT_SECRET` (secret of the `si-admin` service account) and `APP_PUBLIC_URL` (the public base URL of the app; default `http://localhost:8080`, compose sets it from `NGINX_HOST_PORT`). Redirect URIs and web origins are explicit; add the production host before 8.7.
- Clients: `si-web` (public, Authorization Code + PKCE S256, direct access grants off), `si-api` (audience only), `si-admin` (service account for the Admin API: manage-users, view-users, query-users, view-events, manage-events).
- Links in Keycloak e-mails (set password, reset) use `KEYCLOAK_PUBLIC_URL`: the backend sends it as `X-Forwarded-Proto/Host/Port` on every Admin API call (Keycloak runs with `KC_PROXY_HEADERS=xforwarded`). Set it to the address users open in the browser.
- The backend reaches Keycloak at `KEYCLOAK_URL` (container network) and expects tokens whose `iss` is `KEYCLOAK_PUBLIC_URL/realms/smart-inventory`. Compose sets both for the backend, from `NGINX_HOST_PORT`.
- Dev login user: `KC_DEV_PASSWORD='<password>' deploy/scripts/kc-dev-user.sh <username> <email>` (dev only; the password never goes into a file).
- Email OTP: the extension is installed and its `email-otp-form` authenticator is available; it is not wired into the browser flow yet (D-029). MFA through TOTP, WebAuthn and recovery codes (feature `recovery-codes`) can be enabled per user.

## Troubleshooting
| Symptom | Fix |
|---------|-----|
| `/api/v1/me/` returns 401 with a fresh token | `iss` of the token differs from `KEYCLOAK_PUBLIC_URL/realms/smart-inventory`: open the app through the same URL the backend was configured with (`NGINX_HOST_PORT`) |
| Login loops back to Keycloak | `KEYCLOAK_PUBLIC_URL` must match the browser URL; check redirect URIs in the realm |
| 401 on every API call | clock skew between containers, or wrong `KEYCLOAK_API_AUDIENCE` |
| Bangla shows as boxes in PDFs | fonts missing from the backend image (`fonts-noto-core` / bundled Noto Sans Bengali) |
| Emails not arriving in dev | open Mailpit at :8025; check worker logs (`make logs s=worker`) |
| "No space left on device" | prune old images: `docker image prune -a` (never delete volumes) |
