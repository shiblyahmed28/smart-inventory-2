# Structure and architecture: Smart Inventory

## Architecture
```mermaid
flowchart LR
  U[Browser / phone PWA] --> N[Nginx]
  N --> F[React 19 static build]
  N --> B[Django 6 + DRF API - gunicorn]
  N --> K[Keycloak 26 under /auth/]
  B --> D[(PostgreSQL 18)]
  B --> R[(Redis 7)]
  R --> W[Celery worker + beat]
  W --> D
  B --> A[Adapters: mock / real]
  W --> A
  A -.-> X[SMTP, SMS, accounting files, printers, RFID/BLE, Ollama]
  B -. JWKS + Admin API .-> K
```

One deployable **modular monolith** in Docker Compose. The SPA signs in with Keycloak (OIDC Authorization Code + PKCE)
and calls the API with a bearer token. DRF validates the JWT against Keycloak's JWKS and provisions the user on first
request; **authorization (roles, permissions, warehouse scope) lives in our database**, not in Keycloak. Celery runs
emails, notifications, large reports, imports, snapshots and scheduled jobs. Files are on a Docker volume
(S3/MinIO optional) and downloaded through short-lived signed URLs. Everything works offline.

## Folder map
```
smart-inventory/
├── AGENTS.md  CLAUDE.md  README.md  TODO.md  CHANGELOG.md  .env.example  Makefile  docker-compose.yml
├── .claude/ commands/ agents/ settings.json       .github/ .kilocode/ .agent/  (one-line pointers to AGENTS.md)
├── deploy/
│   ├── nginx/          dev.conf, prod.conf, security headers
│   ├── keycloak/       Dockerfile (built in 0.3), realm-export.json (no secrets; `${...}` placeholders), themes/spectrum, providers/ (pinned jar + SHA256SUMS)
│   └── scripts/        backup.sh, restore.sh, smoke.sh, offline-bundle.sh
├── backend/
│   ├── config/         settings/base.py dev.py test.py prod.py · urls.py · celery.py · asgi/wsgi
│   ├── core/           PLATFORM apps (reusable by other Spectrum products)
│   │   ├── common/          (0.5 added tasks.py = BaseTask + purge task, seeding.py + the `seed_demo` command; built in 0.2: models.py, idempotency.py, events.py, crypto.py, adapters.py, middleware.py,
│   │   │                    logging.py, exceptions.py, api/{exceptions,pagination,filters,fields,permissions,health}.py)
│   │   │                    base models (UUIDv7, timestamps, OrgOwned, SoftDelete, Versioned), API conventions,
│   │   │                    error envelope, pagination, idempotency, events bus, encryption, adapters base, seed framework
│   │   ├── organizations/   Organization, OrgUnit, CostCentre, FiscalYear, Membership, branding (built in 1.1: models, services, selectors, context.py, permissions.py, api/, seed.py)
│   │   ├── accounts/        User (keycloak_sub), Profile, Employee, Preferences; adapters/keycloak_admin (built in 0.5: mock + http); seed.py = demo users
│   │   │                    (built in 0.3: models.py User, authentication.py JWT, services.py JIT provisioning, selectors.py,
│   │   │                    api/ /me/, tests/ jwt_helpers + fixtures used by every later test)
│   │   ├── rbac/            Permission registry, Role, RoleAssignment(scope), effective_scope()
│   │   ├── audit/           AuditLog (append-only), LoginEvent, ApiSession, force logout (built in 2.1: services/, selectors.py, adapters/keycloak_events, tasks.py, api/)
│   │   ├── files/           Attachment, signed URLs (built in 2.1: owners.py = owner-type registry, sniff.py, adapters/storage: local + mock)
│   │   ├── settings_registry/ SettingDefinition/Value, FeatureFlag, NumberSeries, Terminology (built in 2.2: registry.py, `<app>/settings_defs.py`, selectors.get, services.next_number, api/)
│   │   └── notifications/   EventType, Rule, Template, Notification, Delivery, EmailConfiguration; adapters/email, sms (built in 2.3: registry.py + `<app>/events.py`, sandbox.py, adapters/email: smtp + mock, tasks.py)
│   ├── apps/           BUSINESS apps
│   │   ├── masterdata/ warehouses/ imports/ inventory/ identification/ analytics/ workflow/
│   │   ├── procurement/ outbound/ warehouse_ops/ integration/ printing/ profiles/ ai/ hardware/
│   └── tests/          cross-app suites: authz matrix, org isolation, concurrency, ledger property tests, load
└── frontend/
    ├── public/         manifest.webmanifest, icons, fonts/ (Noto Sans Bengali, Inter — bundled)
    ├── e2e/            Playwright specs
    └── src/
        ├── api/        client.ts (token, language, org header, idempotency key), errors.ts (envelope), queryClient.ts, me.ts   [built in 0.4]
        │               FUTURE(0.5+): generated OpenAPI types
        ├── auth/       oidc.ts (PKCE, tokens in memory), AuthProvider, RequireAuth, useCan() stub            [built in 0.4]
        ├── theme/      tokens.ts (4 themes), antd.ts, ThemeProvider, contrast.ts, fonts.css                  [built in 0.4]
        ├── prefs/      guarded localStorage (theme, language, brand colour)                                   [built in 0.4]
        ├── i18n/       en|bn/{common,menu,errors,organizations,accounts,rbac,audit,settings,notifications}.json, digits.ts (Bangla digits, lakh/crore); `pnpm i18n:check` = key parity  [built in 0.4]
        │               the organization's terminology overlay is merged in by `features/settings_registry/TerminologyOverlay.tsx`  [built in 2.4]
        ├── layouts/    AppShell, nav.ts, icons.tsx, ThemeSwitcher, LanguageToggle, shell.css (mockup structure)  [built in 0.4]
        ├── routes/     router.tsx (lazy routes), DashboardPage, PlaceholderPage, NotFoundPage, ErrorPage, SignInCallback  [built in 0.4]
        ├── components/ DataTable, FilterBar, ColumnChooser, QtyInput, MoneyText, ItemPicker, PartyPicker,
        │               WarehousePicker, LocationTreeSelect, StatusTag, DocumentHeader, ApprovalTimeline,
        │               AttachmentList, AuditTrail, ScanInput, CameraScanner, PrintButton, ExportButton
        └── features/<app>/   pages, hooks, forms — same names as the backend apps
```

### Inside every backend app
```
<app>/
├── models.py (or models/)   data + single-row invariants only
├── services.py (or services/) writes: explicit args (actor, organization, …), @transaction.atomic, audit, events
├── selectors.py              reads: always (actor, organization, permission) → effective_scope → queryset
├── events.py                 domain events emitted/handled
├── permissions.py            permission codes registered into the catalogue
├── settings_defs.py          setting definitions registered into Master Settings
├── adapters/                 base.py (interface) + mock.py + real implementations
├── api/serializers.py  api/views.py (thin)  api/urls.py
├── tasks.py                  Celery tasks calling services with a SYSTEM actor + explicit scope
├── admin.py                  read-mostly; never posts stock
├── management/commands/      app seeders used by seed_demo
├── migrations/   tests/   fixtures/
```

## Modules
| Module | Backend app | Frontend feature | Depends on | Spec |
|--------|-------------|------------------|------------|------|
| Common | `core/common` | — (shared `api/`, `components/`) | none | this file |
| Organizations | `core/organizations` | `features/organizations` | common | `modules/organizations.md` |
| Accounts | `core/accounts` | `features/accounts` (+ `auth/`) | organizations | `modules/accounts.md` |
| RBAC | `core/rbac` | `features/rbac` | accounts, organizations | `modules/rbac.md` |
| Audit + files | `core/audit`, `core/files` | `features/audit` | rbac | `modules/audit.md` |
| Settings | `core/settings_registry` | `features/settings_registry` | rbac | `modules/settings_registry.md` |
| Notifications | `core/notifications` | `features/notifications` | settings_registry, rbac | `modules/notifications.md` |
| Master data | `apps/masterdata` | `features/masterdata` | core | `modules/masterdata.md` (backend built in 3.1–3.3: units, conversions, categories, item types, brands, manufacturers, items, SKU, custom fields, search, suppliers, receiver parties; screens, pickers and the setup checklist in 3.4) |
| Warehouses | `apps/warehouses` | `features/warehouses` | masterdata, rbac | `modules/warehouses.md` (backend built in 4.1–4.2: warehouses, location levels, location tree, capacity checks, `can_post_to`, warehouse scope, team, item policies and type rules; screens built in 4.3: `features/warehouses`) |
| Imports | `apps/imports` | `features/imports` | masterdata, warehouses | `modules/integration.md` (built in 3.5: Excel import / export for master data; warehouses and locations added in 4.2) |
| Inventory | `apps/inventory` | `features/inventory` | masterdata, warehouses | `modules/inventory.md` |
| Identification | `apps/identification` | `features/identification` | inventory | `modules/identification.md` |
| Analytics | `apps/analytics` | `features/analytics` | inventory | `modules/analytics.md` |
| Workflow | `apps/workflow` | `features/workflow` | rbac, masterdata, warehouses (document apps register with it, D-080) | `modules/workflow.md` |
| Procurement | `apps/procurement` | `features/procurement` | workflow, inventory | `modules/procurement.md` |
| Outbound | `apps/outbound` | `features/outbound` | workflow, inventory | `modules/outbound.md` |
| Warehouse ops | `apps/warehouse_ops` | `features/warehouse_ops` | workflow, inventory | `modules/warehouse_ops.md` |
| Integration / printing / profiles | `apps/integration`, `apps/printing`, `apps/profiles` | same names | all above | `modules/integration.md` |
| AI | `apps/ai` | `features/ai` | analytics, inventory | `modules/ai.md` |
| Hardware | `apps/hardware` | `features/hardware` | identification | `modules/hardware.md` |

`import-linter` contracts: `core.*` never imports `apps.*`; apps import other apps only through `services`/`selectors`/`events`.

## Request flow (convention)
`React page → api/<app>.ts → DRF view (auth → org header → permission → scope) → services.py / selectors.py → models / adapters`

Permission check order on every endpoint: authenticated & active → `X-Organization-Id` is a membership →
permission held in some scope → object inside that scope (else **404**) → validation (400/422) → state (409).

## The inventory engine
```mermaid
flowchart TD
  Doc[Document service: stock-in, issue, transfer, GRN, audit…] --> PR[PostingRequest lines]
  PR --> P["post_transaction(request, actor, idempotency_key)"]
  P --> V[1 validate: policies, tracking, UOM to base, identification, location status/capacity]
  V --> L[2 lock balance rows in order wh, loc, item, lot, unit, status]
  L --> AV[3 availability: on_hand - reserved >= qty]
  AV --> VAL[4 valuation: WA / FIFO / specific]
  VAL --> W[5 write transaction + lines + movements - append-only]
  W --> B[6 update balances, valuation, units]
  B --> N[7 allocate number]
  N --> AU[8 audit + idempotency record]
  AU --> E[9 on commit: inventory.posted → reorder, notifications, webhooks]
```
Reservations use the same locks. Reversal builds the opposite request and calls `post_transaction`.

## Authorization engine
`core.rbac.selectors.effective_scope(user, organization, permission) → ALL | set(warehouse_ids)` = union over active
assignments whose role holds the permission (scope: inherit role default, organization, org unit subtree, or
warehouse list). Cached per request and in Redis (version bumped on any role/assignment change). Used by DRF
permission classes, every selector, reports, dashboards, exports, search, notifications, Celery jobs and AI tools.
Super Admin is a user flag (ALL everywhere).

## Settings resolution
`settings_registry.get(key, org=, warehouse=, item=)`: item → warehouse → organization → system → definition default.
Each app registers definitions; the Master Settings UI is generated from them.

## Extension points
- New business module: new app + feature folder + module doc + permissions + settings defs (no core change).
- Real adapters replace mocks by setting: SMS, accounting, printers, RFID/BLE, LLM, AD/LDAP (Keycloak federation).
- Industry profiles (settings bundles) for new client types; the Bangladesh Railway edition starts from here.
- Webhooks and `/ext/v1/` API for other systems; Flutter mobile app later uses the same API.
- `core/*` is packaged for reuse in phase 17.

## Cross-cutting
- **Auth:** Keycloak (own realm in this compose), PKCE, MFA (TOTP, recovery codes, passkeys optional, email OTP extension pinned by checksum). Tokens in memory only.
- **Audit:** services write `core.audit` entries for master data, settings, roles/assignments, postings, approvals, exports, logins. Append-only at DB level.
- **Secrets:** `.env` for infrastructure; DB secrets encrypted (Fernet) and write-only; gitleaks in CI.
- **Headers:** CSP `default-src 'self'`, HSTS (prod), `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy` (camera only on scan routes).
- **Config:** environment variables in `.env.example`; business behaviour in Master Settings.

## Performance targets (checked in sub-phase 14.1)
| Operation (200 concurrent users, 5M movements) | p95 |
|---|---|
| Stock enquiry (item × warehouses) | ≤ 300 ms |
| Post a 20-line issue | ≤ 800 ms |
| Item search (100k items, trigram) | ≤ 400 ms |
| Dashboard (8 widgets) | ≤ 1.5 s |
| 50k-row XLSX export | background, ≤ 60 s |
