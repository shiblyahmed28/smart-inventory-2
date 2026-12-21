# Module: Accounts (users, profiles, employees, preferences)

Backend app: `backend/core/accounts/` · Frontend: `frontend/src/features/accounts/ (+ frontend/src/auth/)` · Built in: 0.3, 1.2 · Status: see TODO.md

## Purpose
Local user records linked to Keycloak identities, user profiles, the employee master (people who may receive stock without logging in) and per-user preferences (language, theme, colours, density, saved filters, dashboard layout).

## Users and permissions
| Role / permission | Can |
|---|---|
| `users.user.view/create/edit/deactivate` | manage users in own organization |
| `users.user.reset_password` | send a Keycloak reset-password email |
| `users.session.force_logout` | end another user's sessions |
| every user | edit own profile and preferences |

## Entities
User (keycloak_sub unique, username, email, display name, is_active, is_super_admin), UserProfile (designation, phone, photo, org unit, employee link), Employee (employee no, names bn/en, designation, org unit, optional user), UserPreferences.
(Full columns: `docs/DATABASE.md`.)

## Workflow
No document state machine in this module.

## Business rules
1. Keycloak owns passwords; the app never stores, logs or shows one. Admins can only trigger reset emails.
2. Users are created in Keycloak first, then locally; if the local insert fails, the Keycloak user is removed (compensation).
3. Deactivating a user disables it in Keycloak and ends all sessions; users are never deleted.
4. First request with a new valid token provisions the user just-in-time (exactly one row per `sub`, even under concurrency).
5. Super Admin is bootstrapped by `manage.py create_super_admin`; only super admins manage super admins.

## Screens
| Screen | Route | Mockup | API used |
|---|---|---|---|
| Users list (filters: status, role, search; sortable; column chooser) and create / edit form | /admin/users | theme.html#stock (list pattern) | `/users/`, `/roles/` (filter) |
| User detail: Profile · Memberships · Roles (assignments with scope chips, assign, revoke) · Sessions (placeholder until 2.4); deactivate and reset password ask to type the username | /admin/users/:id | list + tabs | `/users/{id}/`, `/memberships/`, `/users/{id}/effective-access/`, `/role-assignments/` |
| Employees (list, create, edit, deactivate) | /admin/employees | list pattern | `/employees/` |
| My profile (read only) | /profile | header user menu | `/me/` |
| Preferences: theme, language, density, primary colour with contrast check | /preferences | header user menu | `/me/preferences/` |

**As built (1.5).** Screens are in `frontend/src/features/accounts/`; buttons are hidden with `useCan()` / `PermissionGate` (the API checks again). Create-user never shows or sends a password: the sign-in service e-mails the link (`send_invite`); if the e-mail fails the form says so and points to “Reset password”. Preferences are saved on the server (`/me/preferences/`) and applied on every browser: the first sign-in of a user on a browser sends what that browser already had (theme, language, colour) to the server, later sign-ins take the server's values (`layouts/PreferencesSync.tsx`). Density is stored and exposed as `data-density` on `<html>`; background and text colour are stored by the API but not yet offered (TBD). `GET /users/?role=<id>` filters by role.

## Integrations / adapters
| Adapter | Interface | Demo | Real (later) |
|---|---|---|---|
| KeycloakAdminAdapter | create/update/enable/disable user, reset email, sessions, logout | MockKeycloakAdmin (recorded responses) in tests; real container in dev | client Keycloak / AD-LDAP federation |

## As built (0.3)
- `core/accounts/models.py` `User`: `keycloak_sub` (unique), `username` (unique), `email`, `display_name`, `is_active`, `is_super_admin`, `last_login_at`. No password field. `AUTH_USER_MODEL = accounts.User`; `django.contrib.auth` is not installed (D-028).
- `authentication.KeycloakJWTAuthentication` validates the token (see `docs/API.md` Authentication); `services.provision_user` creates or updates the row from claims (profile follows Keycloak; `is_active` and `is_super_admin` never come from a token; `last_login_at` refreshed at most every 5 minutes).
- `GET /api/v1/me/`: the caller's own basics. `organizations` and `permissions` are empty until 1.1 / 1.4.
- Test helpers for every later test: `core/accounts/tests/jwt_helpers.py` (local RSA key, `FakeJWKSClient`, `make_token`) and `fixtures.py` (autouse `fake_jwks`, `token_factory`, `auth_client`, `user_factory`), registered in `backend/conftest.py`.
- Cross-app `backend/tests/test_authorization_matrix.py` lists every `/api/v1/` route with its expected result for a signed-in user without permissions; a new route fails the suite until it is added.
- Not built yet (later sub-phases): user management API and screens (1.2/1.5), user administration through the Keycloak admin adapter (1.2; the adapter itself exists since 0.5), login history and force logout (2.1).

## Open points
- none (the audit entries of 1.2 are domain events `accounts.*` until the audit app exists, 2.1)

## As built (0.5)
- `adapters/keycloak_admin.py`: `KeycloakAdminAdapter` (`ensure_user`, `delete_user`) with `MockKeycloakAdmin` (in memory) and `HttpKeycloakAdmin` (Admin API, `si-admin` client credentials, secret from `.env`, never logged). Chosen by `ADAPTERS["keycloak_admin"]` (`KEYCLOAK_ADMIN_ADAPTER`).
- `seed.py`: the 12 demo users of `docs/MANUALS.md`, created once and never modified; `--reset` leaves them alone: deleting a Keycloak user gives the next one a new id, and the local row of someone who already signed in would then clash (D-029); use `make down v=-v` to start from nothing. Local `accounts_user` rows still appear on first login (D-029).

## As built (1.2)
- **Models** (`models.py`): `UserProfile`, `Employee` (organization-owned, soft delete; the user link is `Employee.user`), `UserPreferences`. Migration `accounts/0002`.
- **Keycloak admin adapter** (`adapters/keycloak_admin.py`): `create_user` (returns the Keycloak id = token `sub`), `update_user`, `set_enabled`, `send_actions_email`, `require_totp`, `list_sessions`, `logout_user`, `delete_user_by_id`, plus the 0.5 seeding calls. `HttpKeycloakAdmin` caches the service-account token until shortly before it expires, renews it once on a 401, and retries unreachable/502/503/504 twice (never a 4xx). `MockKeycloakAdmin` records every call (`calls`, `accounts`, `fail_next`) so tests can assert on them. Chosen by `KEYCLOAK_ADMIN_ADAPTER` (`mock` default, `http` in the dev stack).
- **Services** (`services.py`): `create_user` (Keycloak first, then profile, preferences, membership, optional employee link in one DB transaction; on a local failure `delete_user_by_id` compensates), `update_user` (Keycloak call inside the transaction: a refusal rolls the local edit back), `deactivate_user` (disable + end sessions + `is_active=False`, all or nothing; not yourself), `reactivate_user`, `send_reset_password` (Keycloak e-mail, never a password), employees, `update_preferences`, `create_super_admin`. Adapter errors become 409 `identity_conflict` or 503.
- **Invitation:** a new user gets Keycloak's UPDATE_PASSWORD e-mail link. If the mail cannot be sent the account is kept and the answer says `invite_sent: false`; an admin sends it again with `reset-password`.
- **Deactivation is global:** `User.is_active` belongs to the person, so deactivating a user who is a member of two organizations ends their access to both. Per-organization removal is "deactivate the membership" (`/memberships/`).
- **`manage.py create_super_admin --email <e> --username <u> [--name <n>]`:** creates the Keycloak user with a random 16-character temporary password (UPDATE_PASSWORD forced) and the local row with `is_super_admin`, no membership. The password is printed once and never stored or logged.
- **Seeder `accounts` (1.3):** also creates the local rows of the demo users with their real Keycloak id (so memberships, roles and employee links can be seeded; first sign-in finds the row).
- **Seeder `employees`** (order 30): an employee for each demo user except `superadmin` (number `EMP-00nn`, e-mail `<username>@demo.invalid`, organization unit from MANUALS) and 20 receivers without logins (`EMP-0101…0120`). It links `employee.user` when the local user row exists, so run `make seed` again after the first sign-ins.
- **Audit:** each write publishes `accounts.user.created|updated|deactivated|reactivated|password_reset_sent` and `accounts.employee.*` after commit. The audit entries themselves are written directly by the services in the same transaction (D-039); the events feed notifications (2.3).
- **Built after 1.2:** role assignments (1.3), permission codes (1.4), screens (1.5). **Not built (later):** force logout and login history (2.1), HR sync (13.2).
