# Dependencies: Smart Inventory

Third-party components, pinned versions and licences. Updated whenever a dependency is added (needs a D-entry).
Application packages (Python, npm) are added from 0.2 / 0.4 onward.

## Runtime images (docker-compose.yml)
| Component | Version / tag | Licence | Used for |
|---|---|---|---|
| PostgreSQL | `postgres:18` | PostgreSQL Licence | database (UUIDv7, NUMERIC) |
| Redis | `redis:7.4-alpine` | BSD-3-Clause (7.x) | Celery broker, cache |
| Keycloak | `quay.io/keycloak/keycloak:26.8.2` (built locally with the extension) | Apache-2.0 | identity (OIDC, MFA) |
| Nginx | `nginx:1.28-alpine` | BSD-2-Clause | reverse proxy, static files |
| email-otp-authenticator (Keycloak extension) | `v1.8.1` (built for KC 26.8.1, runs on 26.8.2) | Unlicense | email one-time codes, `deploy/keycloak/providers/` (D-029) |
| Mailpit | `axllent/mailpit:v1.34.0` | MIT | dev mail catcher (profile `dev`) |
| Python | `python:3.13-slim` | PSF | backend base image |
| Node | `node:26-alpine` | MIT | frontend build stage only |
| Apache ECharts (`echarts`) | `^6.1.0` | Apache-2.0 | dashboard charts (8.2) |
| react-grid-layout | `^3.1.0` | MIT | dashboard card grid (8.2) |

## Frontend packages (frontend/package.json, locked in `pnpm-lock.yaml`)
| Package | Licence | Used for |
|---|---|---|
| react 19, react-dom | MIT | UI |
| react-router 8 | MIT | routing (lazy routes) |
| antd 6 | MIT | UI kit, CSS-variables mode (D-010) |
| @tanstack/react-query 5 | MIT | server state |
| i18next, react-i18next | MIT | Bangla / English |
| oidc-client-ts | Apache-2.0 | Authorization Code + PKCE against Keycloak |
| Dev: vite 8, @vitejs/plugin-react, typescript 6.0, eslint 10 + typescript-eslint + eslint-plugin-react-hooks + eslint-plugin-i18next, prettier | MIT / Apache-2.0 / BSD | build, lint, types, no literal strings in JSX |
| Dev: vitest, jsdom, @testing-library/*, msw 3 | MIT | unit tests |
| Dev: @playwright/test | Apache-2.0 | end-to-end tests |
| Fonts (files copied to `public/fonts/`, packages kept as dev dependencies): @fontsource-variable/inter, @fontsource/noto-sans-bengali | SIL OFL 1.1 | bundled fonts, no network fonts |

## Tooling
| Component | Version | Licence | Used for |
|---|---|---|---|
| uv | latest stable (host) | MIT / Apache-2.0 | Python packages (D-026) |
| pnpm | 12.x (host) | MIT | JS packages (D-026) |
| gitleaks | v8.24.2 (pre-commit) / action v2 | MIT | secret scanning |
| GitHub Actions | `checkout@v4`, `setup-uv@v5`, `setup-node@v4` | MIT | CI |

## Backend packages (backend/pyproject.toml, locked in `backend/uv.lock`)
| Package | Licence | Used for |
|---|---|---|
| Django 6.1 | BSD-3-Clause | web framework |
| djangorestframework | BSD-3-Clause | REST API |
| drf-spectacular, drf-spectacular-sidecar | BSD-3-Clause | OpenAPI schema; Swagger UI assets served locally (no CDN) |
| django-environ | MIT | settings from environment variables |
| psycopg[binary] 3 | LGPL-3.0 (dynamic link) | PostgreSQL driver |
| redis (client) | MIT | health check, Celery broker access |
| celery 5 | BSD-3-Clause | background jobs (wired in 0.5) |
| cryptography | Apache-2.0 / BSD | Fernet encryption of secrets stored in the database |
| gunicorn | MIT | WSGI server |
| PyJWT[crypto] | MIT | validating Keycloak RS256 access tokens (D-029) |
| Dev only: pytest, pytest-django, factory-boy, ruff, black, mypy, django-stubs, djangorestframework-stubs, import-linter | MIT / BSD / Apache-2.0 | tests, lint, types, architecture contracts |
