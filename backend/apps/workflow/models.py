"""Approval chains and the approvals under way (9.1, DECISIONS B11).

A chain (`ApprovalWorkflow`) is design; an `ApprovalInstance` carries its own copy of the steps and approvers, so
editing a chain never changes an approval that is waiting.
"""

# FUTURE(after v2.0): parallel branches / BPMN would extend `ApprovalStep` here.

from __future__ import annotations

from decimal import Decimal

from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.db import models
from django.db.models import Q

from core.common.models import BaseModel, OrgOwnedModel, SoftDeleteModel, VersionedModel


class StepMode(models.TextChoices):
    ANY_ONE = "ANY_ONE", "Any one approver"
    ALL_REQUIRED = "ALL_REQUIRED", "Every approver"
    MIN_N_OF_M = "MIN_N_OF_M", "At least N of the approvers"


class InstanceStatus(models.TextChoices):
    PENDING = "PENDING", "Waiting"
    APPROVED = "APPROVED", "Approved"
    REJECTED = "REJECTED", "Rejected"
    RETURNED = "RETURNED", "Returned"
    CANCELLED = "CANCELLED", "Withdrawn"


class ActionKind(models.TextChoices):
    APPROVE = "APPROVE", "Approve"
    REJECT = "REJECT", "Reject"
    RETURN = "RETURN", "Return"
    DELEGATE = "DELEGATE", "Delegate"


class ApprovalWorkflow(BaseModel, OrgOwnedModel, SoftDeleteModel, VersionedModel):
    document_type = models.CharField(max_length=40)
    name_en = models.CharField(max_length=200)
    name_bn = models.CharField(max_length=200, blank=True, default="")
    priority = models.PositiveIntegerField(default=100)  # the lowest matching one wins
    conditions = models.JSONField(default=dict, blank=True)  # all must hold; empty: always

    class Meta:
        ordering = ["document_type", "priority", "id"]
        indexes = [models.Index(fields=["organization", "document_type", "priority"], name="wf_org_type_idx")]


class ApprovalStep(BaseModel, OrgOwnedModel):
    workflow = models.ForeignKey(ApprovalWorkflow, on_delete=models.CASCADE, related_name="steps")
    order = models.PositiveIntegerField()
    mode = models.CharField(max_length=20, choices=StepMode.choices, default=StepMode.ANY_ONE)
    min_approvals = models.PositiveIntegerField(default=1)  # used by MIN_N_OF_M
    org_unit_head = models.BooleanField(default=False)  # the head of the requester's organization unit
    permission_holders = models.BooleanField(default=False)  # whoever may approve this document in its warehouse
    resolver = models.CharField(max_length=60, blank=True, default="")  # a registered resolver's code (CR-105)
    # the step applies from this value, or from this many times the warehouse's limit; neither: it always applies
    min_amount = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    min_qty_factor = models.DecimalField(max_digits=12, decimal_places=6, null=True, blank=True)
    optional = models.BooleanField(default=False)  # first step only: a warehouse may switch it off

    class Meta:
        ordering = ["order"]
        constraints = [
            models.UniqueConstraint(fields=["workflow", "order"], name="wf_step_order_unique"),
            models.CheckConstraint(condition=Q(min_approvals__gte=1), name="wf_step_min_positive"),
        ]


class ApprovalStepRole(BaseModel, OrgOwnedModel):
    step = models.ForeignKey(ApprovalStep, on_delete=models.CASCADE, related_name="roles")
    role = models.ForeignKey("rbac.Role", on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["step", "role"], name="wf_step_role_unique")]


class ApprovalStepUser(BaseModel, OrgOwnedModel):
    step = models.ForeignKey(ApprovalStep, on_delete=models.CASCADE, related_name="users")
    user = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["step", "user"], name="wf_step_user_unique")]


class ApprovalInstance(BaseModel, OrgOwnedModel, VersionedModel):
    document_type = models.CharField(max_length=40)
    document_id = models.UUIDField()
    document_number = models.CharField(max_length=60, blank=True, default="")
    document_version = models.PositiveIntegerField(default=1)  # an approval of an older draft counts for nothing
    warehouse = models.ForeignKey(
        "warehouses.Warehouse", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    org_unit = models.ForeignKey(
        "organizations.OrgUnit", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    requester = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    authors = ArrayField(models.UUIDField(), default=list, blank=True)  # nobody of these approves their own
    workflow = models.ForeignKey(ApprovalWorkflow, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    steps = models.JSONField(default=list, blank=True)  # [{order, mode, n, roles, users, head, holders, approvers}]
    current_step = models.PositiveIntegerField(default=0)  # index into `steps`
    waiting_on = ArrayField(models.UUIDField(), default=list, blank=True)  # who has yet to act on the current step
    status = models.CharField(max_length=10, choices=InstanceStatus.choices, default=InstanceStatus.PENDING)
    completed_at = models.DateTimeField(null=True, blank=True)
    reminded_at = models.DateTimeField(null=True, blank=True)  # or when the current step began

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "document_type", "document_id"],
                condition=Q(status="PENDING"),
                name="wf_one_pending_per_document",
            )
        ]
        indexes = [
            models.Index(fields=["organization", "status", "reminded_at"], name="wf_inst_status_idx"),
            models.Index(fields=["organization", "document_type", "document_id"], name="wf_inst_document_idx"),
            GinIndex(fields=["waiting_on"], name="wf_inst_waiting_idx"),
        ]


class ApprovalAction(BaseModel, OrgOwnedModel):
    instance = models.ForeignKey(ApprovalInstance, on_delete=models.CASCADE, related_name="actions")
    step = models.PositiveIntegerField()
    actor = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="+")
    action = models.CharField(max_length=10, choices=ActionKind.choices)
    comment = models.CharField(max_length=500, blank=True, default="")
    delegated_to = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["instance", "step", "actor"], condition=Q(action="APPROVE"), name="wf_one_approval_per_person"
            )
        ]


class RequisitionState(models.TextChoices):
    """CONCEPT §52, DECISIONS B10. SUBMITTED is passing: a submitted requisition waits, or is approved at once."""

    DRAFT = "DRAFT", "Draft"
    PENDING_APPROVAL = "PENDING_APPROVAL", "Waiting for approval"
    APPROVED = "APPROVED", "Approved"
    PARTIALLY_ISSUED = "PARTIALLY_ISSUED", "Partly issued"
    COMPLETED = "COMPLETED", "Completed"
    REJECTED = "REJECTED", "Rejected"
    CANCELLED = "CANCELLED", "Cancelled"
    EXPIRED = "EXPIRED", "Expired"


class Priority(models.TextChoices):
    NORMAL = "NORMAL", "Normal"
    URGENT = "URGENT", "Urgent"


class Requisition(BaseModel, OrgOwnedModel, VersionedModel):
    """A person asks a store for items."""

    number = models.CharField(max_length=40)
    warehouse = models.ForeignKey("warehouses.Warehouse", on_delete=models.PROTECT, related_name="+")
    requester = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="+")
    employee = models.ForeignKey("accounts.Employee", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    org_unit = models.ForeignKey(
        "organizations.OrgUnit", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    state = models.CharField(max_length=20, choices=RequisitionState.choices, default=RequisitionState.DRAFT)
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.NORMAL)
    required_by = models.DateField(null=True, blank=True)
    purpose = models.CharField(max_length=500, blank=True, default="")
    remarks = models.CharField(max_length=1000, blank=True, default="")
    submitted_at = models.DateTimeField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_comment = models.CharField(max_length=500, blank=True, default="")
    # collection (9.4)
    slot = models.ForeignKey(
        "workflow.CollectionSlot", null=True, blank=True, on_delete=models.PROTECT, related_name="requisitions"
    )
    reminded_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)  # not collected by then: the hold is given up
    code_digest = models.CharField(max_length=64, blank=True, default="")  # of the handover code; never the code
    code_expires_at = models.DateTimeField(null=True, blank=True)
    code_attempts = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "number"], name="uniq_requisition_number"),
        ]
        indexes = [
            models.Index(fields=["organization", "state"], name="wf_req_state"),
            models.Index(fields=["organization", "warehouse"], name="wf_req_warehouse"),
            models.Index(fields=["organization", "requester"], name="wf_req_requester"),
        ]

    def __str__(self) -> str:
        return self.number


class RequisitionLine(BaseModel, OrgOwnedModel):
    """One item asked for. `qty` is in `uom`; every `base_*` quantity is in the item's base unit."""

    requisition = models.ForeignKey(Requisition, on_delete=models.CASCADE, related_name="lines")
    line_no = models.PositiveSmallIntegerField()
    item = models.ForeignKey("masterdata.Item", on_delete=models.PROTECT, related_name="+")
    uom = models.ForeignKey("masterdata.UOM", on_delete=models.PROTECT, related_name="+")
    qty = models.DecimalField(max_digits=18, decimal_places=6)
    base_qty = models.DecimalField(max_digits=18, decimal_places=6)
    approved_base_qty = models.DecimalField(max_digits=18, decimal_places=6, default=Decimal(0))
    issued_base_qty = models.DecimalField(max_digits=18, decimal_places=6, default=Decimal(0))
    returned_base_qty = models.DecimalField(max_digits=18, decimal_places=6, default=Decimal(0))
    last_issued_at = models.DateTimeField(null=True, blank=True)  # set by the issue (9.4)
    purpose = models.CharField(max_length=300, blank=True, default="")
    # what the entitlement rules said at submit: [{rule, mode, allowed, used, asked, period}]
    entitlement = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["line_no"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(approved_base_qty__gte=0, approved_base_qty__lte=models.F("base_qty")),
                name="wf_line_approved",
            ),
            models.CheckConstraint(
                condition=models.Q(issued_base_qty__gte=0, issued_base_qty__lte=models.F("approved_base_qty")),
                name="wf_line_issued",
            ),
            models.CheckConstraint(
                condition=models.Q(returned_base_qty__gte=0, returned_base_qty__lte=models.F("issued_base_qty")),
                name="wf_line_returned",
            ),
            models.UniqueConstraint(fields=["requisition", "line_no"], name="uniq_requisition_line"),
            models.CheckConstraint(condition=models.Q(qty__gt=0), name="requisition_line_qty_gt_0"),
        ]


class EntitlementWho(models.TextChoices):
    ROLE = "ROLE", "Role"
    DESIGNATION = "DESIGNATION", "Designation"
    ORG_UNIT = "ORG_UNIT", "Organization unit"
    EMPLOYEE = "EMPLOYEE", "Employee"


class EntitlementPeriod(models.TextChoices):
    DAY = "DAY", "Day"
    MONTH = "MONTH", "Month"
    QUARTER = "QUARTER", "Quarter"
    YEAR = "YEAR", "Year"


class EntitlementMode(models.TextChoices):
    WARN = "WARN", "Warn"
    BLOCK = "BLOCK", "Block"
    EXTRA_APPROVAL = "EXTRA_APPROVAL", "Needs one more approval"


class EntitlementRule(BaseModel, OrgOwnedModel, SoftDeleteModel):
    """How much of an item (or a category) someone may draw per period. `qty` counts base units."""

    who_type = models.CharField(max_length=15, choices=EntitlementWho.choices)
    role = models.ForeignKey("rbac.Role", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    designation = models.CharField(max_length=150, blank=True, default="")
    org_unit = models.ForeignKey(
        "organizations.OrgUnit", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    employee = models.ForeignKey("accounts.Employee", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    item = models.ForeignKey("masterdata.Item", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    category = models.ForeignKey(
        "masterdata.Category", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    qty = models.DecimalField(max_digits=18, decimal_places=6)
    period = models.CharField(max_length=10, choices=EntitlementPeriod.choices)
    mode = models.CharField(max_length=15, choices=EntitlementMode.choices)
    extra_role = models.ForeignKey("rbac.Role", null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(qty__gte=0), name="entitlement_qty_gte_0"),
            models.CheckConstraint(
                condition=models.Q(item__isnull=False, category__isnull=True)
                | models.Q(item__isnull=True, category__isnull=False),
                name="entitlement_one_what",
            ),
            models.CheckConstraint(
                condition=~models.Q(mode="EXTRA_APPROVAL") | models.Q(extra_role__isnull=False),
                name="entitlement_extra_needs_role",
            ),
        ]


class CollectionSlot(BaseModel, OrgOwnedModel, SoftDeleteModel):
    """A time a store hands things over; requesters pick one."""

    warehouse = models.ForeignKey("warehouses.Warehouse", on_delete=models.PROTECT, related_name="+")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    capacity = models.PositiveSmallIntegerField(default=1)  # requisitions that may pick it
    note = models.CharField(max_length=200, blank=True, default="")

    class Meta:
        ordering = ["starts_at", "id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="wf_slot_order"),
            models.CheckConstraint(condition=models.Q(capacity__gt=0), name="wf_slot_capacity"),
        ]
        indexes = [models.Index(fields=["organization", "warehouse", "starts_at"], name="wf_slot_when")]


class HandoverMethod(models.TextChoices):
    CODE = "CODE", "One-time code"
    REQUESTER = "REQUESTER", "Confirmed by the requester"
    ATTACHMENT = "ATTACHMENT", "Signature or photo"


class RequisitionIssue(BaseModel, OrgOwnedModel):
    """One time goods left the store for a requisition, and whether receipt has been confirmed."""

    requisition = models.ForeignKey(Requisition, on_delete=models.CASCADE, related_name="issues")
    transaction = models.ForeignKey("inventory.InventoryTransaction", on_delete=models.PROTECT, related_name="+")
    issued_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="+")
    # [{"line": id, "location": id, "lot": id|null, "unit": id|null, "qty": "1.000000"}]
    picks = models.JSONField(default=list)
    reversed_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    confirmed_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    method = models.CharField(max_length=12, choices=HandoverMethod.choices, blank=True, default="")
    attachment_id_ref = models.UUIDField(null=True, blank=True)  # the signature or photo, a `files.Attachment`

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["organization", "requisition"], name="wf_issue_requisition")]


class CustodyState(models.TextChoices):
    OPEN = "OPEN", "With the holder"
    RETURNED = "RETURNED", "Returned"
    WRITTEN_OFF = "WRITTEN_OFF", "Written off"
    TRANSFERRED = "TRANSFERRED", "Handed to another person"
    CANCELLED = "CANCELLED", "Issue reversed"


class CustodyRecord(BaseModel, OrgOwnedModel):
    """A returnable thing somebody holds, from the issue that gave it to them until it is accounted for. Quantities are
    in the item's base unit; what is still out is qty - returned - written off - handed on."""

    warehouse = models.ForeignKey("warehouses.Warehouse", on_delete=models.PROTECT, related_name="+")
    party = models.ForeignKey("masterdata.Party", on_delete=models.PROTECT, related_name="+")
    item = models.ForeignKey("masterdata.Item", on_delete=models.PROTECT, related_name="+")
    lot = models.ForeignKey("inventory.InventoryLot", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    unit = models.ForeignKey(
        "inventory.InventoryUnit", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    qty = models.DecimalField(max_digits=18, decimal_places=6)
    returned_qty = models.DecimalField(max_digits=18, decimal_places=6, default=Decimal(0))
    written_off_qty = models.DecimalField(max_digits=18, decimal_places=6, default=Decimal(0))
    transferred_qty = models.DecimalField(max_digits=18, decimal_places=6, default=Decimal(0))
    state = models.CharField(max_length=12, choices=CustodyState.choices, default=CustodyState.OPEN)
    issued_txn = models.ForeignKey("inventory.InventoryTransaction", on_delete=models.PROTECT, related_name="+")
    received_at = models.DateTimeField()  # when this holder got it
    due_date = models.DateField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    notified_at = models.DateTimeField(null=True, blank=True)  # the last overdue notice

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(qty__gt=0), name="wf_custody_qty"),
            models.CheckConstraint(
                condition=models.Q(
                    qty__gte=models.F("returned_qty") + models.F("written_off_qty") + models.F("transferred_qty")
                ),
                name="wf_custody_accounted",
            ),
        ]
        indexes = [
            models.Index(fields=["organization", "state", "due_date"], name="wf_custody_due"),
            models.Index(fields=["organization", "party"], name="wf_custody_party"),
            models.Index(fields=["organization", "issued_txn"], name="wf_custody_txn"),
        ]

    @property
    def outstanding(self) -> Decimal:
        return self.qty - self.returned_qty - self.written_off_qty - self.transferred_qty


class CustodyEventKind(models.TextChoices):
    RETURN = "RETURN", "Returned"
    TRANSFER = "TRANSFER", "Handed on"
    WRITE_OFF = "WRITE_OFF", "Written off"


class CustodyEvent(BaseModel, OrgOwnedModel):
    record = models.ForeignKey(CustodyRecord, on_delete=models.CASCADE, related_name="events")
    kind = models.CharField(max_length=10, choices=CustodyEventKind.choices)
    qty = models.DecimalField(max_digits=18, decimal_places=6)
    transaction = models.ForeignKey(
        "inventory.InventoryTransaction", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    to_record = models.ForeignKey(
        CustodyRecord, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )  # who it was handed to
    undone = models.BooleanField(default=False)  # its return was reversed

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["organization", "transaction"], name="wf_custody_event_txn")]


class WriteOffState(models.TextChoices):
    PENDING = "PENDING", "Waiting for approval"
    APPROVED = "APPROVED", "Written off"
    REJECTED = "REJECTED", "Rejected"


class CustodyWriteOff(BaseModel, OrgOwnedModel, VersionedModel):
    """A request to write off something lost in custody; the approval engine decides."""

    number = models.CharField(max_length=40)
    record = models.ForeignKey(CustodyRecord, on_delete=models.PROTECT, related_name="write_offs")
    qty = models.DecimalField(max_digits=18, decimal_places=6)
    reason = models.CharField(max_length=500)
    state = models.CharField(max_length=10, choices=WriteOffState.choices, default=WriteOffState.PENDING)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "number"], name="uniq_custody_writeoff_number"),
        ]
