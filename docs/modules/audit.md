# Module: Audit, sessions and attachments

Backend app: `backend/core/audit/, backend/core/files/` · Frontend: `frontend/src/features/audit/ (+ components/AttachmentList)` · Built in: 2.1 · Status: see TODO.md

## Purpose
Traceability: an append-only audit log of business actions, login history pulled from Keycloak events, active API sessions with force logout, and secure file attachments for any record.

## Users and permissions
| Role / permission | Can |
|---|---|
| `audit.log.view` | read audit log (scope-filtered by object) |
| `audit.login.view` | read the login history of the members their scope reaches |
| `users.session.force_logout` | see open sessions and end them |
| `files.attachment.view` | see and download attachments of records they can see |
| `files.attachment.upload` | attach files to records they can see |

For a warehouse-owned record (stock documents, 6.2) the warehouse scope of both the files permission and the record's view permission decides. The default store roles hold both files codes (D-064).
| every user | own login history and sessions |

## Entities
AuditLog (actor, action, object type/id/repr, changes before/after with secrets masked, IP, user agent, request id; append-only), LoginEvent (Keycloak event id unique, type, IP, browser, OS, device, optional offline geo), ApiSession (Keycloak `sid`, started, last seen, ended reason), Attachment (owner type/id, file, sha256, size, content type).
(Full columns: `docs/DATABASE.md`.)

## Workflow
No document state machine in this module.

## Business rules
1. Audit rows can never be updated or deleted (Postgres trigger `prevent_mutation()`).
2. Services write audit entries for master data, settings, roles/assignments, postings, approvals, exports and logins — not raw model signals.
3. Force logout ends the Keycloak session(s) and puts the `sid` (and, for a whole person, an "issued until" mark) on a Redis deny list for `SESSION_DENY_SECONDS` (10 h, the realm's max session lifespan). If Keycloak cannot be reached the caller gets 503; tokens issued so far are already refused, but a Keycloak session the API never saw can still refresh until the call is repeated and succeeds.
3a. A session unseen for `SESSION_IDLE_SECONDS` (1800) is no longer listed as open. Its row is not ended (a live session must never be refused by a guess); the next request lists it again.
3b. Entries without an organization (system-level settings and module flags, provisioning, a person ending their own session) are read by a super admin with `GET /audit-logs/?scope=system`.
4. Downloads only through 5-minute signed URLs after a scope check on the owner object; other organizations get 404.
5. Allowed file types and maximum size are settings; content type is sniffed, not trusted.

## Screens
| Screen | Route | Mockup | API used |
|---|---|---|---|
| Audit log viewer (filters, before/after diff) | /admin/audit | list pattern | `/audit-logs/` |
| Login history | /me/logins, /admin/logins | list pattern | `/login-events/`, `/me/login-events/` |
| Active sessions + Force logout | /me/sessions, /admin/sessions | list pattern | `/sessions/`, `/me/sessions/` |
| History and Attachments (reusable `AuditTrail`, `AttachmentList`) | organization, org unit, user detail | theme.html#item tabs | `/audit-logs/`, `/attachments/` |

**As built (2.4).** `frontend/src/features/audit/` (`AuditLogPage`, `LoginHistoryPage`, `SessionsPage`, `MySessionsPage`, `MyLoginsPage`, and the tables `SessionsTable` / `LoginsTable` that the user detail tabs reuse) and `components/` (`AuditTrail`, `AttachmentList`, `ChangesDiff`, `CursorTable`). Lists are cursor paginated, so they have "Load more" instead of page numbers. The menu entries and the user detail tabs (Sessions, Sign-in history, History) appear only for holders of `users.session.force_logout`, `audit.login.view` and `audit.log.view`; "My sessions" and "My sign-ins" are in the user menu. Ending a session (own: End session; someone else's: Force logout) asks the person to type the user name. A browser whose session was ended gets 401 on its next call; `AuthProvider` then drops its token and goes to the Keycloak sign-in (a second 401 within 15 s of signing in shows the error page instead of looping). `AuditTrail` and `AttachmentList` render nothing without `audit.log.view` / `files.attachment.view`; they are on the organization page and the unit panel of the org-unit page, and a module adds them to its detail pages by passing its owner type (`docs/modules/audit.md` owner registry).
## Integrations / adapters
| Adapter | Interface | Demo | Real (later) |
|---|---|---|---|
| KeycloakEventsAdapter | fetch login/admin events since a cursor | fake events in tests | Keycloak Admin API |
| FileStorage | save/open/delete | local volume | S3/MinIO (optional) |

## As built (2.1, backend; screens in 2.4)
- **Writing entries:** services call `core.audit.services.record(actor, action, obj, changes)` inside their own transaction, so the entry and the change commit or roll back together. `snapshot()` + `diff()` build `changes`; keys that look like secrets are masked at any depth. IP and user agent come from the request context (`AuditContextMiddleware`), the request id from `X-Request-Id`.
- **Audited now:** organizations, org units, cost centres, fiscal years, memberships; users (create, update, deactivate, reactivate, reset e-mail, just-in-time provisioning), employees, preferences; roles and role assignments; force logout; attachment uploads and issued download links. Postings are audited from 5.2.
- **Login history:** `audit.sync_login_events` runs every 5 minutes, re-reads the last 15 minutes and dedups on the Keycloak event id. Keycloak's stored events have no User-Agent; it is filled from the `ApiSession` with the same `sid` once that session has called the API. Country and city need a GeoLite2 file at `GEOIP_DB_PATH`.
- **Sessions:** a row per Keycloak `sid`, created by the first API call of the session. Force logout writes a deny entry to Redis first (per `sid`; for "all sessions" also "tokens issued until now"), then calls Keycloak. An ended row is refused even if Redis was flushed.
- **Who sees whose sessions and sign-ins:** members of the active organization within the caller's unit scope, minus super admins and minus people with a membership in another organization (those are for a super admin).
- **Attachments:** owner types are registered in `core/files/owners.py`; a new module registers its documents there. Allowed types and the size limit are Master Settings (`files.allowed_types`: PDF, PNG, JPEG, WebP, DOCX, XLSX without macros, CSV, TXT; `files.max_upload_mb`: 10, at most 25 = the proxy limit). Bytes are behind the `file_storage` adapter (`local` under `backend/var/attachments`, `mock` in tests).

## Open points
- Organization logo (2.4): an image attached to the organization can be chosen as its logo (`PUT /organization-logo/`); the shell shows it to every member. The bytes are served through the API with the bearer token (no signed link), so a member without `files.attachment.view` still sees it.
- Virus scanning: 14.2. S3/MinIO storage: 14.3.
