# Module: Approvals, requisitions, entitlements, custody

Backend app: `backend/apps/workflow/` · Frontend: `frontend/src/features/workflow/` · Built in: 9.1–9.6 · Status: see TODO.md

## Purpose
A generic approval engine reused by every document type; requisitions with entitlement rules, reservation on approval, issue against the requisition at a collection slot with handover confirmation; custody of returnable items issued to people.

## Users and permissions
| Role / permission | Can |
|---|---|
| `workflow.requisition.create/view` | own requisitions |
| `workflow.requisition.approve` | act on approval steps |
| `workflow.requisition.issue` | issue against requisitions |
| `workflow.requisition.view_all` | all requisitions in scope |
| `workflow.approval.manage` | design approval chains |
| `workflow.entitlement.manage` | entitlement rules |
| `workflow.custody.manage` | custody register, hand over, ask for write-off |
| `workflow.custody.clearance` | clearance of an employee (organization-wide) |

## Entities
ApprovalWorkflow (document type, priority, conditions), ApprovalStep (order, mode ANY_ONE/ALL_REQUIRED/MIN_N_OF_M, n), step roles/users, ApprovalInstance (resolved approvers snapshot), ApprovalAction (APPROVE/REJECT/RETURN/DELEGATE, comment); Requisition (+ lines requested/approved/issued/returned), EntitlementRule (who × what × qty per period × mode WARN/BLOCK/EXTRA_APPROVAL), CollectionSlot, RequisitionIssue (one handover: picks, how receipt was confirmed), CustodyRecord, CustodyEvent, CustodyWriteOff. The demo profile seeds one entitlement rule (pens).
(Full columns: `docs/DATABASE.md`.)

## Approval engine (built in 9.1)
A document type registers itself (`adjustment`, `transfer` so far) with what the engine needs: warehouse, value,
categories, who wrote it, its approve and write permissions, and what to do when approved, rejected or returned.

| Rule | |
|---|---|
| Chain | the active one with the lowest `priority` whose conditions all hold; none: 422 `no_approval_workflow`, or approved at once with `workflow.<doc>.auto_approve_if_no_rule` |
| Approvers of a step | named users, holders of named roles, the requester's unit head, and/or everyone who may approve that document; only active members who may approve it in that warehouse. Too few: 422 `no_approver` |
| Completion | any one, every one, or N different people |
| Own work | refused for the requester and all authors unless `workflow.allow_self_approval` |
| Return / reject | need a comment. Return: the document stays a draft. Reject: the document is cancelled |
| Change of the draft | withdraws the waiting approval |
| Delegation | with `workflow.allow_delegation`, to another person who may approve there ("Hand to someone else") |
| Reminders | every `workflow.reminder_hours` (hourly job) |

Adjustments and transfers use it when `inventory.adjustment_approval` / `inventory.transfer_approval` is on (D-080).

### Resolvers, thresholds, optional first step (CR-105, D-088)
- **Resolver:** an app or edition calls `registry.register_resolver(Resolver(code, name_en, name_bn, resolve))` in
  `ready()`; a step may name the code. `resolve(ResolveContext)` returns user ids. They are filtered like everyone
  else: an active member holding the approve permission for the warehouse.
- **Thresholds per step:** `min_amount` (document value) and `min_qty_factor` (largest share any item's quantity takes
  of the warehouse's maximum stock, else reorder quantity). Either one reached is enough; unknown counts as reached.
- **Optional first step:** left out in a warehouse whose `workflow.<type>.optional_first_step` is off.
- A chain must keep one step that always applies. A warehouse's own chain is a chain with a warehouse condition and a
  lower priority number. Running approvals keep the steps they started with.
- **Child documents:** `services/split.spawn_children` groups a document's lines by matching chain and starts an
  approval for each child the document's app creates. No built-in document splits yet.

## Requisitions (backend built in 9.3)
Draft → submit (entitlements checked) → the approval engine (document type `requisition`; default chain: anyone who may
approve requisitions for that store or for the requester's unit) → approved. Return puts it back to draft, reject ends
it, the requester may cancel until it is issued. Holding and issuing are below (9.4).

| Who sees it | |
|---|---|
| Requester | their own, drafts included |
| Approver | what waits for them or what they answered |
| Store (`workflow.requisition.issue`) | submitted ones of their warehouses |
| `workflow.requisition.view_all` | submitted ones of their warehouses and units |

Entitlement rules count what was **issued** less returns in the current day, month, fiscal quarter or fiscal year. A
unit rule is one quota shared by the unit and those below; the others are per person. BLOCK refuses the submit,
EXTRA_APPROVAL adds one step for the rule's role, WARN is only shown (D-081).

## Holding, issuing, collecting (backend built in 9.4)
Approval holds the stock (first expiry first). When there is not enough: `workflow.reservation_shortage` WAIT holds what
there is and takes the rest when stock arrives (every 15 minutes, or "reserve"); PARTIAL approves only what could be
held (if nothing could, the request waits). The store issues through the posting service: the hold becomes one on
exactly what was picked, the ISSUE consumes it, the rest is held again; never above the approved quantity. Reversing an
issue owes and holds the goods again. What is not collected in `workflow.reservation_expiry_days` expires.

Receipt is confirmed per requisition for everything issued so far: by the requester signed in, by the store with the
one-time code sent only to the requester (30 minutes, 5 tries, wrong tries audited), or with a signature or photo
attached to the requisition. Collection times are set by the store and chosen by the requester, who is reminded
`workflow.collection_reminder_hours` before. Printable bilingual Requisition & Issue Note: `…/note/`.

## Requisition screens (9.5)
| Screen | Path | Who |
|---|---|---|
| My requisitions, and all one may see | `/requisitions` | `workflow.requisition.view` |
| New / draft / detail: items with availability, entitlement badge and approved quantity (an approver it waits for may lower it), collection time, issues and receipt, attachments, approvals, print note | `/requisitions/new`, `/requisitions/:id` | view; writing needs `create` |
| Store queue and collection times | `/requisitions/queue` | `workflow.requisition.issue` |
| Issue: what is held, where to take it from, scan to mark or to take another unit | `/requisitions/:id/issue` | `issue` |

The dashboard's pending approvals count includes requisitions of the stores in view. Entitlement rules have an API but
no screen yet (TBD).

## Custody (built 9.6)
- Every ISSUE of a returnable item opens a record for its receiver inside the posting transaction
  (`posting.on_posted`); every RETURN closes records oldest first: by unit for a serialized thing, else by the returning
  party, item and lot. Reversing an issue cancels its records (refused once anything was returned, handed on or written
  off); reversing a return reopens them. Returns of goods issued on a requisition also count back to its entitlement.
- Due date: the item type's `custody_days`, else `workflow.custody_default_days`; 0 means none. Handing on keeps it.
- Hand over to another employee or party is immediate and audited. Whether it needs approval: TBD.
- A lost thing is written off through the approval engine (document type `custody_writeoff`, approver needs
  `inventory.adjustment.post`, one default step, self-approval rules apply). Approval posts a RETURN into the
  warehouse's quarantine place and an ADJUSTMENT out with reason LOST (D-083).
- A daily task tells holder and store in-charge about overdue records, again every 7 days.

## Workflow
```mermaid
stateDiagram-v2
  [*] --> DRAFT
  DRAFT --> SUBMITTED
  SUBMITTED --> PENDING_APPROVAL: chain exists
  SUBMITTED --> APPROVED: no approval needed
  PENDING_APPROVAL --> APPROVED: final step done → reserve stock
  PENDING_APPROVAL --> DRAFT: RETURN with comment
  PENDING_APPROVAL --> REJECTED
  APPROVED --> PARTIALLY_ISSUED: ISSUE consumes reservation
  PARTIALLY_ISSUED --> COMPLETED
  APPROVED --> COMPLETED
  APPROVED --> EXPIRED: not collected → release
  PARTIALLY_ISSUED --> EXPIRED
  DRAFT --> CANCELLED
  PENDING_APPROVAL --> CANCELLED
  APPROVED --> CANCELLED: releases reservation
```

## Business rules
1. Approved requisitions reserve stock; the physical issue consumes the reservation; never issue above the approved quantity.
2. Self-approval is blocked unless `workflow.allow_self_approval`.
3. An approver outside the document's warehouse scope cannot act (404).
4. Concurrent approve clicks produce one transition (version + lock).
5. Entitlement BLOCK stops submit; EXTRA_APPROVAL inserts a step; WARN only shows.
6. No matching workflow → error unless `workflow.<doc>.auto_approve_if_no_rule`.
7. Custody opens automatically on ISSUE of a returnable item; overdue items notify the holder and the store; losses need an approved write-off (ADJUSTMENT LOST).
8. A clearance API answers 'does this employee still hold items?' (for HR exit).

## Screens
| Screen | Route | Mockup | API used |
|---|---|---|---|
| Approvals inbox (built 9.2): filter by kind, approve / return / reject with a comment | /approvals | theme.html#requisition | `/approvals/inbox/`, `/approvals/{id}/act/` |
| Approvals card (built 9.2, `components/ApprovalTimeline`): rounds, steps, who answered and who is next, "Ask for approval" | /adjustments/:id, /transfers/:id | theme.html#requisition | `/approvals/document/`, `POST /approvals/` |
| Approval chain designer + "who would approve" (built 9.2) | /admin/approval-workflows | theme.html#roles (editor pattern) | `/approval-workflows/`, `…/preview/` |
| My requisitions / create (mobile-friendly) | /requisitions | theme.html#issue | `/requisitions/` |
| Requisition detail + approval timeline | /requisitions/:id | theme.html#requisition | `/requisitions/{id}/` |
| Store queue + issue against requisition | /requisitions/queue | theme.html#issue | `/requisitions/{id}/issue/` |
| Custody register (hand over, write off) | /custody | list pattern | `/custody/` |
| My custody | /custody/mine | list pattern | `/custody/mine/` |
| Employee's custody and clearance (drawer) | /admin/employees | list pattern | `/custody/clearance/` |

## Integrations / adapters
| Adapter | Interface | Demo | Real (later) |
|---|---|---|---|
| OTP delivery | send code | in-app + email (Mailpit) | SMS adapter (13.5) |

## Open points
- TBD with the client: whether handing custody to another person needs approval.
- Goods issued before 9.6 have no custody record; the module flag `custody` is not enforced (no module flag is yet).

Screens: entitlement limits at `/admin/entitlements` (`workflow.entitlement.manage`).
