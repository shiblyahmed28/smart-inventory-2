from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from core.accounts.models import User
from core.common.api.fields import UTCDateTimeField

from .. import registry, selectors
from ..models import (
    ActionKind,
    ApprovalAction,
    ApprovalInstance,
    ApprovalStep,
    ApprovalWorkflow,
    CollectionSlot,
    CustodyRecord,
    CustodyWriteOff,
    EntitlementMode,
    EntitlementPeriod,
    EntitlementRule,
    EntitlementWho,
    Priority,
    Requisition,
    RequisitionIssue,
    RequisitionLine,
    StepMode,
)
from ..services import engine


class StepSerializer(serializers.ModelSerializer[ApprovalStep]):
    roles = serializers.SerializerMethodField()
    users = serializers.SerializerMethodField()

    class Meta:
        model = ApprovalStep
        fields = (
            "order", "mode", "min_approvals", "org_unit_head", "permission_holders", "roles", "users", "resolver",
            "optional", "min_amount", "min_qty_factor",
        )  # fmt: skip

    def get_roles(self, step: ApprovalStep) -> list[str]:
        return sorted(str(x.role_id) for x in step.roles.all())

    def get_users(self, step: ApprovalStep) -> list[str]:
        return sorted(str(x.user_id) for x in step.users.all())


class WorkflowSerializer(serializers.ModelSerializer[ApprovalWorkflow]):
    steps = StepSerializer(many=True, read_only=True)

    class Meta:
        model = ApprovalWorkflow
        fields = (
            "id", "document_type", "name_en", "name_bn", "priority", "conditions", "is_active", "version", "steps",
        )  # fmt: skip


class StepInputSerializer(serializers.Serializer[dict[str, Any]]):
    mode = serializers.ChoiceField(choices=StepMode.choices, default=StepMode.ANY_ONE)
    min_approvals = serializers.IntegerField(min_value=1, max_value=50, default=1)
    org_unit_head = serializers.BooleanField(default=False)
    permission_holders = serializers.BooleanField(default=False)
    roles = serializers.ListField(child=serializers.UUIDField(), required=False, max_length=50)
    users = serializers.ListField(child=serializers.UUIDField(), required=False, max_length=50)
    resolver = serializers.CharField(required=False, allow_blank=True, max_length=60)
    optional = serializers.BooleanField(default=False)
    min_amount = serializers.DecimalField(
        max_digits=20, decimal_places=6, min_value=Decimal(0), required=False, allow_null=True, default=None
    )
    min_qty_factor = serializers.DecimalField(
        max_digits=12, decimal_places=6, min_value=Decimal(0), required=False, allow_null=True, default=None
    )


class ResolverSerializer(serializers.Serializer[dict[str, Any]]):
    code = serializers.CharField()
    name_en = serializers.CharField()
    name_bn = serializers.CharField()


class WorkflowInputSerializer(serializers.Serializer[dict[str, Any]]):
    document_type = serializers.CharField(max_length=40)
    name_en = serializers.CharField(max_length=200)
    name_bn = serializers.CharField(max_length=200, required=False, allow_blank=True)
    priority = serializers.IntegerField(min_value=0, max_value=100000, required=False)
    conditions = serializers.DictField(required=False)
    steps = StepInputSerializer(many=True)


class ActionSerializer(serializers.ModelSerializer[ApprovalAction]):
    at = UTCDateTimeField(source="created_at")
    actor_name = serializers.CharField(source="actor.display_name")
    delegated_to_name = serializers.CharField(source="delegated_to.display_name", default=None)

    class Meta:
        model = ApprovalAction
        fields = ("id", "step", "actor", "actor_name", "action", "comment", "delegated_to_name", "at")


class InstanceSerializer(serializers.ModelSerializer[ApprovalInstance]):
    requester_name = serializers.CharField(source="requester.display_name", default=None)
    warehouse_code = serializers.CharField(source="warehouse.code", default=None)
    created_at = UTCDateTimeField()
    link = serializers.SerializerMethodField()
    step_count = serializers.SerializerMethodField()

    class Meta:
        model = ApprovalInstance
        fields = (
            "id", "document_type", "document_id", "document_number", "warehouse", "warehouse_code", "requester",
            "requester_name", "status", "current_step", "step_count", "created_at", "link", "document_version",
        )  # fmt: skip

    def get_link(self, instance: ApprovalInstance) -> str:
        kind = registry.get(instance.document_type)
        return kind.link(instance.document_id) if kind else ""

    def get_step_count(self, instance: ApprovalInstance) -> int:
        return len(instance.steps)


class PersonSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    name = serializers.CharField()


class StepPeopleSerializer(serializers.Serializer[dict[str, Any]]):
    order = serializers.IntegerField()
    mode = serializers.ChoiceField(choices=StepMode.choices)
    needed = serializers.IntegerField()
    approvers = PersonSerializer(many=True)


def step_people(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Steps as the engine keeps them, with the people named."""
    ids = {x for step in steps for x in step["approvers"]}
    names = {str(u.pk): u.display_name for u in User.objects.filter(pk__in=ids)}
    return [
        {
            "order": step["order"],
            "mode": step["mode"],
            "needed": engine.needed(step),
            "approvers": [{"id": x, "name": names.get(x, "")} for x in step["approvers"]],
        }
        for step in steps
    ]


class DocumentQuerySerializer(serializers.Serializer[dict[str, Any]]):
    document_type = serializers.CharField(max_length=40)
    document_id = serializers.UUIDField()
    warehouse = serializers.UUIDField()


class PreviewSerializer(serializers.Serializer[dict[str, Any]]):
    document_type = serializers.CharField(max_length=40)
    warehouse = serializers.UUIDField()
    requester = serializers.UUIDField(required=False, allow_null=True, default=None)
    value = serializers.DecimalField(max_digits=20, decimal_places=6, required=False, allow_null=True, default=None)
    category_ids = serializers.ListField(child=serializers.UUIDField(), required=False, default=list, max_length=50)
    qty_ratio = serializers.DecimalField(
        max_digits=20, decimal_places=6, min_value=Decimal(0), required=False, allow_null=True, default=None
    )


class PreviewResultSerializer(serializers.Serializer[dict[str, Any]]):
    workflow = WorkflowSerializer(allow_null=True)
    auto_approved = serializers.BooleanField()
    steps = StepPeopleSerializer(many=True)


class InstanceDetailSerializer(InstanceSerializer):
    actions = ActionSerializer(many=True)
    steps = serializers.SerializerMethodField()
    waiting_on = serializers.ListField(child=serializers.UUIDField())
    mine = serializers.SerializerMethodField()  # it waits for the one who reads
    workflow_name = serializers.SerializerMethodField()

    class Meta(InstanceSerializer.Meta):
        fields = (*InstanceSerializer.Meta.fields, "steps", "waiting_on", "mine", "actions", "workflow_name")  # type: ignore[assignment]

    def get_mine(self, instance: ApprovalInstance) -> bool:
        return self.context["request"].user.pk in instance.waiting_on

    def get_workflow_name(self, instance: ApprovalInstance) -> dict[str, str] | None:
        chain = instance.workflow
        return {"en": chain.name_en, "bn": chain.name_bn} if chain else None

    @extend_schema_field(StepPeopleSerializer(many=True))
    def get_steps(self, instance: ApprovalInstance) -> list[dict[str, Any]]:
        return step_people(instance.steps)


class DocumentApprovalsSerializer(serializers.Serializer[dict[str, Any]]):
    needs_approval = serializers.BooleanField()
    results = InstanceDetailSerializer(many=True)


class SubmitSerializer(serializers.Serializer[dict[str, Any]]):
    document_type = serializers.CharField(max_length=40)
    document_id = serializers.UUIDField()


class ActSerializer(serializers.Serializer[dict[str, Any]]):
    action = serializers.ChoiceField(choices=ActionKind.choices)
    comment = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
    delegate_to = serializers.UUIDField(required=False, allow_null=True, default=None)


# ---------------------------------------------------------------- requisitions and entitlements (9.3)
class RequisitionLineSerializer(serializers.ModelSerializer[RequisitionLine]):
    item_code = serializers.CharField(source="item.code")
    item_name_en = serializers.CharField(source="item.name_en")
    item_name_bn = serializers.CharField(source="item.name_bn")
    uom_code = serializers.CharField(source="uom.code")
    base_uom_code = serializers.CharField(source="item.base_uom.code")
    available = serializers.SerializerMethodField()  # in base units, at the store, now

    class Meta:
        model = RequisitionLine
        fields = (
            "id", "line_no", "item", "item_code", "item_name_en", "item_name_bn", "uom", "uom_code", "qty",
            "base_qty", "base_uom_code", "approved_base_qty", "issued_base_qty", "returned_base_qty", "purpose",
            "entitlement", "available",
        )  # fmt: skip

    def get_available(self, line: RequisitionLine) -> str:
        return f"{self.context['available'].get(line.item_id, Decimal(0)):.6f}"


class RequisitionSerializer(serializers.ModelSerializer[Requisition]):
    warehouse_code = serializers.CharField(source="warehouse.code")
    requester_name = serializers.CharField(source="requester.display_name")
    org_unit_name_en = serializers.CharField(source="org_unit.name_en", default=None)
    org_unit_name_bn = serializers.CharField(source="org_unit.name_bn", default=None)
    submitted_at = UTCDateTimeField(allow_null=True)
    decided_at = UTCDateTimeField(allow_null=True)
    created_at = UTCDateTimeField()

    class Meta:
        model = Requisition
        fields = (
            "id", "number", "state", "priority", "required_by", "purpose", "remarks", "warehouse", "warehouse_code",
            "requester", "requester_name", "org_unit", "org_unit_name_en", "org_unit_name_bn", "submitted_at",
            "decided_at", "decision_comment", "version", "created_at",
        )  # fmt: skip


class SlotSerializer(serializers.ModelSerializer[CollectionSlot]):
    warehouse_code = serializers.CharField(source="warehouse.code")
    starts_at = UTCDateTimeField()
    ends_at = UTCDateTimeField()
    taken = serializers.IntegerField(default=None)  # how many open requisitions chose it (the list only)

    class Meta:
        model = CollectionSlot
        fields = ("id", "warehouse", "warehouse_code", "starts_at", "ends_at", "capacity", "taken", "note", "is_active")


class SlotInputSerializer(serializers.Serializer[dict[str, Any]]):
    warehouse = serializers.UUIDField()
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    capacity = serializers.IntegerField(min_value=1, max_value=500, required=False)
    note = serializers.CharField(max_length=200, required=False, allow_blank=True)


class SlotChoiceSerializer(serializers.Serializer[dict[str, Any]]):
    slot = serializers.UUIDField()


class PickSerializer(serializers.Serializer[dict[str, Any]]):
    line = serializers.UUIDField()
    location = serializers.UUIDField()
    qty = serializers.DecimalField(max_digits=18, decimal_places=6)  # base unit
    lot = serializers.UUIDField(required=False, allow_null=True)
    unit = serializers.UUIDField(required=False, allow_null=True)
    pool = serializers.UUIDField(required=False, allow_null=True)
    grade = serializers.UUIDField(required=False, allow_null=True)
    identification_method = serializers.ChoiceField(choices=["MANUAL", "SCAN", "CAMERA"], required=False)
    scanned_values = serializers.ListField(child=serializers.CharField(max_length=200), required=False, max_length=50)


class IssueInputSerializer(serializers.Serializer[dict[str, Any]]):
    picks = PickSerializer(many=True, required=False)  # none: everything that is held


class HandoverInputSerializer(serializers.Serializer[dict[str, Any]]):
    code = serializers.CharField(max_length=10, required=False, allow_blank=True)
    attachment = serializers.UUIDField(required=False, allow_null=True)


class HoldSerializer(serializers.Serializer[Any]):
    item = serializers.UUIDField(source="item_id")
    location = serializers.UUIDField(source="location_id")
    location_code = serializers.CharField(source="location.code")
    lot = serializers.UUIDField(source="lot_id", allow_null=True)
    lot_no = serializers.CharField(source="lot.lot_no", default=None)
    unit = serializers.UUIDField(source="unit_id", allow_null=True)
    pool = serializers.UUIDField(source="pool_id")
    pool_code = serializers.CharField(source="pool.code")
    grade = serializers.UUIDField(source="grade_id")
    grade_code = serializers.CharField(source="grade.code")
    unit_oid = serializers.CharField(source="unit.oid", default=None)
    qty = serializers.SerializerMethodField()

    def get_qty(self, row: Any) -> str:
        return f"{row.qty - row.used:.6f}"


class IssueSerializer(serializers.ModelSerializer[RequisitionIssue]):
    number = serializers.CharField(source="transaction.number")
    issued_by_name = serializers.CharField(source="issued_by.display_name")
    issued_at = UTCDateTimeField(source="created_at")
    confirmed_at = UTCDateTimeField(allow_null=True)
    reversed_at = UTCDateTimeField(allow_null=True)

    class Meta:
        model = RequisitionIssue
        fields = (
            "id", "transaction", "number", "issued_by_name", "issued_at", "picks", "confirmed_at", "method",
            "reversed_at",
        )  # fmt: skip


class StoreSerializer(serializers.Serializer[Any]):
    id = serializers.UUIDField()
    code = serializers.CharField()
    name_en = serializers.CharField()
    name_bn = serializers.CharField()


class QuantityLineSerializer(serializers.Serializer[dict[str, Any]]):
    line = serializers.UUIDField()
    qty = serializers.DecimalField(max_digits=18, decimal_places=6)


class QuantitiesSerializer(serializers.Serializer[dict[str, Any]]):
    lines = QuantityLineSerializer(many=True, allow_empty=False)


class RequisitionDetailSerializer(RequisitionSerializer):
    may_adjust = serializers.SerializerMethodField()  # the reader is an approver it waits for
    lines = serializers.SerializerMethodField()
    holds = serializers.SerializerMethodField()
    issues = serializers.SerializerMethodField()
    slot = SlotSerializer(allow_null=True)
    expires_at = UTCDateTimeField(allow_null=True)

    class Meta(RequisitionSerializer.Meta):
        fields = (*RequisitionSerializer.Meta.fields, "lines", "holds", "issues", "slot", "expires_at", "may_adjust")  # type: ignore[assignment]

    def get_may_adjust(self, requisition: Requisition) -> bool:
        user = self.context["request"].user
        return requisition.state == "PENDING_APPROVAL" and selectors.waits_for(
            user, requisition.organization, requisition.pk
        )

    @extend_schema_field(HoldSerializer(many=True))
    def get_holds(self, requisition: Requisition) -> Any:
        # places, lots and units of a store are for who works with it; the lines say what is held for the others
        if not selectors.sees_places(self.context["request"].user, requisition):
            return []
        return HoldSerializer(selectors.holds(requisition), many=True).data

    @extend_schema_field(IssueSerializer(many=True))
    def get_issues(self, requisition: Requisition) -> Any:
        rows = requisition.issues.select_related("transaction", "issued_by")
        return IssueSerializer(rows, many=True).data

    @extend_schema_field(RequisitionLineSerializer(many=True))
    def get_lines(self, requisition: Requisition) -> Any:
        lines = list(requisition.lines.select_related("item__base_uom", "uom").order_by("line_no"))
        held = selectors.available(requisition.organization, requisition.warehouse_id, [x.item_id for x in lines])
        return RequisitionLineSerializer(lines, many=True, context={**self.context, "available": held}).data


class RequisitionLineInputSerializer(serializers.Serializer[dict[str, Any]]):
    item = serializers.UUIDField()
    qty = serializers.DecimalField(max_digits=18, decimal_places=6)
    uom = serializers.UUIDField(required=False, allow_null=True)
    purpose = serializers.CharField(max_length=300, required=False, allow_blank=True)


class RequisitionInputSerializer(serializers.Serializer[dict[str, Any]]):
    warehouse = serializers.UUIDField()
    org_unit = serializers.UUIDField(required=False, allow_null=True)
    priority = serializers.ChoiceField(choices=Priority.choices, required=False)
    required_by = serializers.DateField(required=False, allow_null=True)
    purpose = serializers.CharField(max_length=500, required=False, allow_blank=True)
    remarks = serializers.CharField(max_length=1000, required=False, allow_blank=True)
    lines = RequisitionLineInputSerializer(many=True)


class EntitlementSerializer(serializers.ModelSerializer[EntitlementRule]):
    role_name = serializers.CharField(source="role.name_en", default=None)
    org_unit_name = serializers.CharField(source="org_unit.name_en", default=None)
    employee_name = serializers.CharField(source="employee.name_en", default=None)
    item_code = serializers.CharField(source="item.code", default=None)
    item_name = serializers.CharField(source="item.name_en", default=None)
    category_name = serializers.CharField(source="category.name_en", default=None)

    class Meta:
        model = EntitlementRule
        fields = (
            "id", "who_type", "role", "role_name", "designation", "org_unit", "org_unit_name", "employee",
            "employee_name", "item", "item_code", "item_name", "category", "category_name", "qty", "period", "mode",
            "extra_role", "is_active",
        )  # fmt: skip


class EntitlementInputSerializer(serializers.Serializer[dict[str, Any]]):
    who_type = serializers.ChoiceField(choices=EntitlementWho.choices)
    role = serializers.UUIDField(required=False, allow_null=True)
    designation = serializers.CharField(max_length=150, required=False, allow_blank=True)
    org_unit = serializers.UUIDField(required=False, allow_null=True)
    employee = serializers.UUIDField(required=False, allow_null=True)
    item = serializers.UUIDField(required=False, allow_null=True)
    category = serializers.UUIDField(required=False, allow_null=True)
    qty = serializers.DecimalField(max_digits=18, decimal_places=6, min_value=Decimal(0))
    period = serializers.ChoiceField(choices=EntitlementPeriod.choices)
    mode = serializers.ChoiceField(choices=EntitlementMode.choices)
    extra_role = serializers.UUIDField(required=False, allow_null=True)


class WriteOffSummarySerializer(serializers.ModelSerializer[CustodyWriteOff]):
    class Meta:
        model = CustodyWriteOff
        fields = ("number", "qty", "reason")


class CustodySerializer(serializers.ModelSerializer[CustodyRecord]):
    warehouse_code = serializers.CharField(source="warehouse.code")
    holder_name_en = serializers.CharField(source="party.display_name_en")
    holder_name_bn = serializers.CharField(source="party.display_name_bn")
    item_code = serializers.CharField(source="item.code")
    item_name_en = serializers.CharField(source="item.name_en")
    item_name_bn = serializers.CharField(source="item.name_bn")
    unit_code = serializers.CharField(source="item.base_uom.code")
    lot_no = serializers.CharField(source="lot.lot_no", default=None)
    oid = serializers.CharField(source="unit.oid", default=None)
    issue_number = serializers.CharField(source="issued_txn.number")
    outstanding = serializers.DecimalField(max_digits=18, decimal_places=6)
    received_at = UTCDateTimeField()
    closed_at = UTCDateTimeField(allow_null=True)
    overdue = serializers.SerializerMethodField()
    waiting_write_offs = serializers.SerializerMethodField()

    class Meta:
        model = CustodyRecord
        fields = (
            "id", "warehouse", "warehouse_code", "party", "holder_name_en", "holder_name_bn", "item", "item_code",
            "item_name_en", "item_name_bn", "unit_code", "lot_no", "oid", "qty", "outstanding", "state",
            "issued_txn", "issue_number", "received_at", "due_date", "closed_at", "overdue", "waiting_write_offs",
        )  # fmt: skip

    def get_overdue(self, record: CustodyRecord) -> bool:
        return bool(record.state == "OPEN" and record.due_date and record.due_date < timezone.localdate())

    @extend_schema_field(WriteOffSummarySerializer(many=True))
    def get_waiting_write_offs(self, record: CustodyRecord) -> Any:
        waiting = [x for x in record.write_offs.all() if x.state == "PENDING"]
        return WriteOffSummarySerializer(waiting, many=True).data


class HandOverSerializer(serializers.Serializer[dict[str, Any]]):
    employee = serializers.UUIDField(required=False, allow_null=True)
    party = serializers.UUIDField(required=False, allow_null=True)
    qty = serializers.DecimalField(max_digits=18, decimal_places=6, required=False, allow_null=True)


class WriteOffInputSerializer(serializers.Serializer[dict[str, Any]]):
    reason = serializers.CharField(max_length=500)
    qty = serializers.DecimalField(max_digits=18, decimal_places=6, required=False, allow_null=True)


class WriteOffSerializer(serializers.ModelSerializer[CustodyWriteOff]):
    class Meta:
        model = CustodyWriteOff
        fields = ("id", "number", "record", "qty", "reason", "state")


class ClearanceSerializer(serializers.Serializer[Any]):
    employee = serializers.UUIDField()
    clear = serializers.BooleanField()
    items = CustodySerializer(many=True)
