# Module: Notifications and email

Backend app: `backend/core/notifications/` · Frontend: `frontend/src/features/notifications/` · Built in: 2.3 (SMS channel 13.5) · Status: see TODO.md

## Purpose
Turns domain events into in-app notifications, emails and (later) SMS, according to rules admins configure. Holds the SMTP configuration with a test button.

## Users and permissions
| Role / permission | Can |
|---|---|
| `notifications.rule.manage` | create/edit rules and templates |
| `settings.email.manage` | edit SMTP settings, send test email |
| every user | read own notifications, mark read |

## Entities
EventType (code e.g. `inventory.low_stock`, module, payload schema), NotificationRule (event, channels IN_APP/EMAIL/SMS, recipients: roles-in-scope, users, warehouse roles, explicit emails; throttle), NotificationTemplate (event, channel, language, subject, body), Notification (in-app), NotificationDelivery (channel, recipient, status, attempts, error), EmailConfiguration (host, port, TLS, user, password encrypted write-only, from, reply-to, admin BCC).
(Full columns: `docs/DATABASE.md`.)

## Workflow
```mermaid
flowchart LR
  E[Domain event after commit] --> R{Matching active rules}
  R --> RC[Resolve recipients inside the event's warehouse scope]
  RC --> T[Render sandboxed template bn/en]
  T --> C1[In-app]
  T --> C2[Email via Celery]
  T --> C3[SMS via adapter - 13.5]
  C2 --> D[Delivery log + retries]
```

## Business rules
1. A role recipient receives an event only if the event's warehouse is inside that assignment's scope.
2. Templates render in a sandbox (whitelisted filters, autoescape); `{{ settings.SECRET_KEY }}` renders nothing.
3. SMTP settings in Master Settings win over `.env`; the password is encrypted and write-only.
4. System notifications BCC the address in `ADMIN_NOTIFICATION_EMAIL` (setting `notifications.admin_bcc`).
5. Dev email goes to Mailpit; the demo sender is the Gmail account whose app password lives only in `.env`.

## Screens
| Screen | Route | Mockup | API used |
|---|---|---|---|
| Bell + notification list | header, /notifications | theme.html header bell | `/notifications/` |
| Notification rules | /admin/notifications/rules | theme.html#settings | `/notification-rules/`, `/event-types/` |
| Email settings + Send test | /admin/settings/email | theme.html#settings | `/email-config/`, `/email-config/test/` |
| Wording (template editor with preview) | /admin/notifications/rules, tab Wording | theme.html#settings | `/notification-templates/`, `/notification-templates/preview/` |
| E-mail log | /admin/notifications/rules, tab E-mail log | list pattern | `/notification-deliveries/` |

**As built (2.4).** `frontend/src/features/notifications/`. The bell (`NotificationBell`, header) polls `/notifications/unread-count/` every minute, shows the count (99+ above 99) and opens a drawer with the newest ten; opening one marks it read and follows its link when it is a path inside the app; "Mark all read" and "View all" (`/notifications`) are in the drawer. **Rules** (tab Rules): list with an on/off switch, an editor for event, channels, recipients (the person it is about, roles, roles at the warehouse of the event, named people, other addresses) and throttle; for a private event only "the person it is about" is offered. **Wording**: pick event, channel and language; the fields start from the product's wording or the organization's own; Preview calls `/notification-templates/preview/` and shows each variable as `[name]`; Save creates or updates; "Back to the standard wording" removes the organization's text. **E-mail settings** has the server form (the password field is never filled in and is left out of the request when untouched) and **Send test email** (to a typed address, or to the user's own), which shows "sent" or a plain reason; the message appears in Mailpit in dev.

## Integrations / adapters
| Adapter | Interface | Demo | Real (later) |
|---|---|---|---|
| EmailAdapter | send(message) → provider id | Mailpit (SMTP) / in-memory in tests | Gmail app password / client SMTP |
| SmsAdapter (13.5) | send, status, balance | MockSmsAdapter | Bangladeshi gateway adapters |

## Event catalogue (as built in 2.3; later modules add rows)
| Event | When | Default rule (e-mail + in-app) | Private | Admin BCC |
|---|---|---|---|---|
| `accounts.user.created` | an administrator creates a user | holders of `ORG_ADMIN` whose scope covers the user's unit | no | yes |
| `accounts.user.password_reset_sent` | an administrator sends a reset link | the person | yes | yes |
| `rbac.assignment.created` | a role is assigned | the person | no | yes |
| `analytics.report.ready` / `analytics.report.failed` | a background report is made, or could not be (8.3) | the person who asked | no | no |
| `inventory.monthly_snapshot_ready` | a month's snapshot is taken (8.6); PDF and XLSX attached, scoped per recipient | roles ORG_ADMIN, STORE_INCHARGE, MANAGEMENT | yes | no |
| `inventory.posted` (5.1; published from 5.2) | a stock transaction is posted | warehouse `STORE_INCHARGE` and `ORG_ADMIN`, in-app; **created switched off** (one per posting: an organization turns it on) | no | no |
| `inventory.reversed` (5.1) | a stock transaction is reversed | the same, in-app + e-mail | no | no |
| `inventory.negative_stock_warning` (5.1) | a posting takes a balance below zero in a warehouse that allows it | the same, in-app + e-mail | no | no |
| `audit.login.new_device` | a session starts with a browser and system never seen for that person (not the first session ever) | the person, through their default organization | yes | yes |

## As built (2.3, backend; screens in 2.4)
- **Add an event:** publish the domain event with `organization_id` and describe it in your app's `events.py` with an `EventTypeDef` (context builder, default wording in en and bn, default rule). Nothing else: the handler, rules and templates pick it up.
- **Scope:** the context builder reports the event's `warehouse_id` or `org_unit_id`. Role recipients are chosen with `rbac.selectors.user_ids_with_role_in_scope`; a named user must hold the event type's `permission` there. A role recipient is chosen by the rule's author and is **not** checked against the event type's `permission`: whoever holds that role in the event's scope receives the event (review N6, by design). Warehouse lists in assignments arrive with 4.2.
- **Private events** (`subject_only`) go to the person they are about, whatever a rule says.
- **Delivery:** one Celery task per event fans out, one per e-mail sends. A failed e-mail is tried 4 times with backoff and then logged as `FAILED`. A person matched by several rules gets one message per channel.
- **Default rules** are created for every new organization and by `make seed`.

`DefaultRule.enabled` (5.1, default true): a definition may ask for its default rule to be created switched off (`is_active` false); `ensure_default_rules` honours it, and an organization switches the rule on from the rules screen.

## Open points
- SMS: 13.5. Inventory events: 5.x onward.

## Inventory warnings (built in 6.7)
| Event | When | Default rule |
|---|---|---|
| `inventory.low_stock` | a posting or reservation leaves available (on hand less reserved, issuable statuses) at or below the warehouse's reorder point; once per unresolved warning | in-app + e-mail to `STORE_INCHARGE` covering the warehouse, admin BCC |
| `inventory.expiring` | daily at 07:00, one digest per warehouse holding lots that expire within `inventory.expiry_alert_days` | same |
