# Review of phase 2 (2026-12-18)

Reviewer: `phase-reviewer` agent, read-only, at commit 40246db. Verdict: **PASS WITH FIXES** (no blockers). The fixes
are in the commit `fix(audit): review phase 2 — …`; decisions in D-043.

## Should fix before closing
| # | Finding | Resolution |
|---|---|---|
| S1 | Audit entries without an organization (system settings and module flags, session end by the person, provisioning) can be read by nobody | FIXED: `GET /audit-logs/?scope=system`, super admin only; tests `test_a_super_admin_reads_the_entries_that_belong_to_no_organization` (failed first), `test_an_organization_admin_cannot_ask_for_the_system_entries` |
| S2 | Session list never drops sessions that Keycloak let time out; `EXPIRED` never set | FIXED as a display filter (`SESSION_IDLE_SECONDS`); rows are deliberately not ended (a live session would be refused); test `test_a_session_the_realm_let_time_out_is_not_listed_but_is_not_ended` (failed first) |
| S3 | "Sign out everywhere" is weaker than documented when Keycloak is down | DOCUMENTED (D-043 (3), API.md, `docs/modules/audit.md`, module docstring): a 503 must be repeated |
| S4 | No test for the 401 handling in `AuthProvider` | FIXED: `src/auth/AuthProvider.test.tsx`, 5 tests (drop token and sign in again; second rejection inside 15 s shows the error state; older rejection signs in again; ignored while signing out; ignored when no token was held) |
| S5 | Docs drift (preview 400 for unknown variable, upload limit 100 vs 25, TC-SET-09, stale DEPLOY rows, FileStorage "sign", deny entry lifetime) | FIXED in API.md, audit.md, MANUALS.md, DEPLOY.md |
| S6 | `.env.example` lacks the phase 2 variables | **Needs human** (`.env*` is not readable or editable by the agent); listed in `STATUS.md` and the audit report |

## Nice to have
| # | Finding | Resolution |
|---|---|---|
| N1 | `TRUNCATE` not blocked on the audit table | DEFERRED to 5.1 with a reason (D-043 (5)): a trigger would break Django's test flush; use database privileges |
| N2 | `password_changed` flag masked to `***` in the audit entry | FIXED: key `smtp_login_replaced`; test added |
| N3 | Row lock held during the SMTP call; an unexpected exception leaves a delivery `QUEUED` without a retry cap | OPEN, in `TODO.md` (13.x notification hardening) |
| N4 | Failed sign-ins with an unknown username are visible to nobody | OPEN, in `TODO.md` (super-admin view of user-less events) |
| N5 | Download link is a relative path (breaks with a separate API origin) | OPEN, in `TODO.md` (only when a separate API origin is introduced) |
| N6 | Role recipients skip the permission check | NOTED in `docs/modules/notifications.md` (admin's choice) |
| N7 | Number-series prefix can collide across document types | OPEN, in `TODO.md` (13.3) |

## Verified OK (summary of the reviewer's list)
Organization isolation and scope on every route; login events and sessions limited per D-039 (4); force logout (deny
before Keycloak, per-`sid` and per-user mark, survives a cache flush, 503 is repeatable); signed downloads (own salt,
300 s, scope and permission re-checked on use, `nosniff`, `no-store`); uploads (type from bytes, no HTML/SVG/XML, names
cleaned, no traversal); logo endpoint (PNG/JPEG/WebP only, org-owned attachment, audited); template sandbox (whitelist,
no loaders, autoescape, plain-string context, header injection blocked); SMTP password (encrypted, write-only,
password required again when the target changes, hidden in `repr`, short error codes); 401 handling (only with a token,
loop guard, same-site `returnTo`, tokens in memory); realm (no password grant, explicit origins); audit completeness;
migrations (only `audit.0002` has raw SQL, reversible; none edited); unique and check constraints; no skipped or
weakened tests in the phase diff; thin views; no hard-coded colours; no scope creep.
