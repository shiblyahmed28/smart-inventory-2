# Review: Phase 0 (Foundation), 2026-12-17

Reviewer: `phase-reviewer` agent (read-only). First verdict: **PASS WITH FIXES**, no blockers. Final status after fixes: **PASS**.

| # | Finding | Resolution |
|---|---|---|
| S1 | `seed_demo --reset` deleted Keycloak users; re-created users get a new id and could not sign in again (local row clash) | FIXED: the accounts seeder has no reset (identities are kept); test `test_reset_keeps_identities_so_signed_in_users_still_match`; docs updated; D-031 amended |
| S2 | Built-in `admin-cli` client allowed the password grant | FIXED: `admin-cli` defined in the realm with direct grants off; Playwright test checks `si-web` and `admin-cli` both return 400 `unauthorized_client` on a freshly imported realm |
| S3 | An unfinished idempotency claim blocked a key for 7 days after a killed worker | FIXED: claims older than `IDEMPOTENCY_STALE_AFTER` (5 min) are taken over by exactly one request; tests for takeover and for a fresh claim |
| S4 | Request hash read the raw body; query-string path test proved nothing; no concurrency test | FIXED: hash of the parsed body (canonical JSON); real second-route test; key-order test; two-simultaneous-requests test. `X-Organization-Id` in the hash stays `FUTURE(1.1)` |
| S5 | Logout raced with the guard's sign-in redirect | FIXED: `signing-out` status; guard does not redirect; unit tests |
| S6 | `rgba()` literals outside `src/theme/` | FIXED: CSS variables from `tokens.ts`; the no-literals test now covers `rgb/rgba/hsl/hsla` |
| S7 | CI never ran; unpinned pnpm; `uv sync` not frozen | PARTLY FIXED: pnpm pinned to 12.29.0, `uv sync --frozen`. A real CI run needs a remote: **open, human** |
| S8 | `.env.example` missing 3 optional variables | OPEN, human: the file cannot be read or edited by the agent; listed in `docs/DEPLOY.md` |
| N1 | `set_rollback()` missing in the exception handler | FIXED |
| N2 | Malformed filter value gave 500 | FIXED: 400 with the field name; test |
| N3 | Sign-in attempts updated deactivated accounts | FIXED; test |
| N5 | `returnTo` accepted `//host` | FIXED |
| N6 | Deny-all test accepted 401 or 403 | FIXED: asserts 401 `not_authenticated` |
| N7 | Doc mismatches (testapp migration, adapter timing, port mention) | FIXED |
| N4, N8, N9, N10 | Realm URIs per environment, trailer format, compose hardening, `make check` extras | DEFERRED to 8.7 (production hardening) and noted in TODO.md |

Verified OK by the reviewer: ledger-related rules not yet applicable; no `float`; deny-all default permission and authorization matrix; RS256-only JWT validation; PKCE only; tokens in memory; secrets from `.env`; module layout and import contracts; reversible initial migrations; i18n parity; no skipped tests.
