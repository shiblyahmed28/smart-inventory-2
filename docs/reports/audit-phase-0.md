# Audit: Phase 0 (Foundation), 2026-12-17

Method: the `subphase-auditor` agent audited each prompt against the code; phase-wide checks run by hand.
Evidence for passing items is in each prompt's commit report; this file lists verdicts, gaps and fixes.

## 0.1 Scaffold, Compose, Makefile, CI: first verdict BUGS, now FIXED
| Item | Status | Fix / evidence |
|---|---|---|
| Services, ports, pins, health checks, init SQL, DEPENDENCIES, D-026 | DONE | `docker compose ps` all healthy; `/`, `/api/health/live`, `/auth/` answer |
| `make help` lists every target | BROKEN → FIXED | regex ignored digits, so `e2e` was hidden; `Makefile` help regex now `[a-zA-Z0-9_-]` |
| CI compose job | BROKEN → FIXED | generated `.env` lacked `KEYCLOAK_ADMIN_CLIENT_SECRET`; added; reproduced the failure and the fix with `docker compose config -q` |
| CI backend job | BROKEN → FIXED | had no Postgres/Redis/Mailpit; it now lints on the runner and runs pytest through compose like `make test` |
| `make down -v` | DEVIATION-RECORDED | make swallows `-v`; the working form `make down v=-v` is in the Makefile help and `docs/DEPLOY.md` |
| CI run on a real remote | DEFERRED | no remote exists; carried to the first push (TODO.md) |

## 0.2 Backend skeleton and shared core: CLEAN
All tasks and acceptance criteria DONE (116 tests, ruff/black/mypy/import-linter clean, openapi in sync). Deferred by design: org-isolation on real endpoints (1.1, D-028). Minor notes: one health test makes a real Keycloak call but passes either way.

## 0.3 Keycloak identity: CLEAN
Realm as code, PKCE-only clients, password grant refused (400), JWT validation (expired/issuer/audience/tamper/alg), JIT user once under concurrency, inactive user 401, authorization matrix covers `/api/v1/me/`. gitleaks over all commits: no leaks. Email OTP installed but not wired into the browser flow: DEVIATION-RECORDED (D-029).

## 0.4 Frontend shell: first verdict GAPS, now FIXED
| Item | Status | Fix / evidence |
|---|---|---|
| Colour literals outside `src/theme/` (`#fff` in shell.css, fallback in ThemeSwitcher) | PARTIAL → FIXED | `--color-on-primary` variable from `theme/tokens.ts`; ThemeSwitcher uses `THEMES`; regression test `theme/no-literals.test.ts` |
| Role/scope line without a FUTURE marker | PARTIAL → FIXED | `FUTURE(1.5)` comment in `AppShell.tsx` |
| Everything else (themes, PKCE in memory, i18n parity, fonts, 360 px, e2e) | DONE | 38 Vitest tests, 6 Playwright tests |
| Light primary contrast 3.98:1 | DEVIATION-RECORDED | D-030 and `docs/mockup/README.md` |

## 0.5 Celery, seed_demo, email, tooling: first verdict BUGS, now FIXED (one item left for the human)
| Item | Status | Fix / evidence |
|---|---|---|
| CI green | BROKEN → FIXED (never run) | see 0.1 |
| Email settings test depended on the environment | PARTIAL → FIXED | compares with the same env variables; ruff SIM300 fixed |
| `.env.example` lacks the three new optional variables | MISSING | I cannot read or edit `.env.example` (denied); listed in `docs/DEPLOY.md`; **needs the human** |
| Clean-clone run | PARTIAL | a `make down v=-v && make up migrate seed` run plus Playwright `orgadmin` login passed on this machine; not a fresh `git clone` |
| Pre-commit hooks | PARTIAL | commands tested by hand; `pre-commit` and `gitleaks` binaries are not installed here (gitleaks ran via Docker: no leaks) |

## Phase-wide checks
- Authorization matrix: covers every `/api/v1/` route (`/me/`); health and docs are explicitly public.
- i18n parity: `pnpm i18n:check` OK (3 namespaces).
- Secrets / `print`: no `print(` in non-test code; only the documented demo password constant in `accounts/seed.py` (D-031).
- Migrations: `make migrate-check` OK; `migrate accounts zero` and `migrate common zero`, then forward again, work.
- Docs: DATABASE, API, STRUCTURE, module docs and MANUALS match the code (audited per prompt).
- Manual test cases: MANUALS.md has `TC-AUTH-01..07` and `TC-SCOPE` placeholders.

## Final verdict
**CLEAN** for the code. Open items for the human: add the three optional variables to `.env.example`; push to get a real CI run.
