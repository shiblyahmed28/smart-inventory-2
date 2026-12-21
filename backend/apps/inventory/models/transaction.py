"""The document side of the ledger: a transaction (the header) and its lines (5.1).

A transaction is the business document behind stock movement: what kind, where, for whom, why. Its lines say what
moves. Posting it (5.2, `services/posting.py::post_transaction`, the only writer) turns each line into immutable
`InventoryMovement` rows and updates the balances.

State: DRAFT -> POSTED -> REVERSED, or DRAFT -> CANCELLED. A POSTED transaction never changes, except the single step
to REVERSED that records the reversal (trigger `inventory_transaction_guard`). Its lines are frozen with it.
"""

from __future__ import annotations

from typing import Any, Self

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from core.common.models import BaseModel, OrgOwnedModel

from .guards import LedgerImmutableError, refuse


class TransactionType(models.TextChoices):
    OPENING = "OPENING", "Opening stock"
    RECEIPT = "RECEIPT", "Receipt"
    ISSUE = "ISSUE", "Issue"
    TRANSFER_DISPATCH = "TRANSFER_DISPATCH", "Transfer dispatch"
    TRANSFER_RECEIVE = "TRANSFER_RECEIVE", "Transfer receive"
    RETURN = "RETURN", "Return"
    ADJUSTMENT = "ADJUSTMENT", "Adjustment"
    AUDIT_ADJUSTMENT = "AUDIT_ADJUSTMENT", "Physical audit adjustment"
    STATUS_CHANGE = "STATUS_CHANGE", "Status change"
    DISPOSAL = "DISPOSAL", "Disposal"
    POOL_MOVE = "POOL_MOVE", "Pool or grade move"
    REVERSAL = "REVERSAL", "Reversal"


class TransactionState(models.TextChoices):
    DRAFT = "DRAFT", "Draft"
    POSTED = "POSTED", "Posted"
    REVERSED = "REVERSED", "Reversed"
    CANCELLED = "CANCELLED", "Cancelled"


class TransactionQuerySet(models.QuerySet["InventoryTransaction"]):
    def delete(self) -> tuple[int, dict[str, int]]:
        if self.exclude(state=TransactionState.DRAFT).exists():
            refuse("A posted, reversed or cancelled transaction")
        return super().delete()

    def for_org(self, organization: Any) -> Self:
        return self.filter(organization_id=getattr(organization, "pk", organization))


class InventoryTransaction(BaseModel, OrgOwnedModel):
    number = models.CharField(max_length=40)
    txn_type = models.CharField(max_length=20, choices=TransactionType.choices)
    state = models.CharField(max_length=10, choices=TransactionState.choices, default=TransactionState.DRAFT)
    # The document that caused it (a requisition, a goods receipt, a transfer ...): its type and id, no FK, because
    # it can be any table of any module.
    source_doc_type = models.CharField(max_length=40, blank=True, default="")
    source_doc_id = models.UUIDField(null=True, blank=True)
    warehouse = models.ForeignKey("warehouses.Warehouse", on_delete=models.PROTECT, related_name="+")
    counterparty = models.ForeignKey(
        "masterdata.Party", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )  # who receives the stock (an issue) or hands it in (a return)
    reason_code = models.CharField(max_length=40, blank=True, default="")  # an `AdjustmentReason.code`
    remarks = models.TextField(blank=True, default="")
    # Money value of the whole document (sum of its movements), set when it is posted: NUMERIC(20,6), never float.
    total_value = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    posted_at = models.DateTimeField(null=True, blank=True)
    posted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    reverses = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversal_of_set"
    )  # on a REVERSAL: the transaction it cancels out
    reversed_by = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversed_set"
    )  # on a REVERSED transaction: the REVERSAL that cancelled it
    idempotency_key = models.CharField(max_length=64, blank=True, default="")

    objects = TransactionQuerySet.as_manager()  # type: ignore[misc]

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "number"], name="inventory_txn_org_number_uniq"),
            models.CheckConstraint(
                condition=Q(state__in=["DRAFT", "CANCELLED"]) | Q(posted_at__isnull=False),
                name="inventory_txn_posted_has_time",
            ),
            # `reversed_by` and the REVERSED state are set in the same statement, never one without the other.
            models.CheckConstraint(
                condition=(Q(state="REVERSED") & Q(reversed_by__isnull=False))
                | (~Q(state="REVERSED") & Q(reversed_by__isnull=True)),
                name="inventory_txn_reversed_link",
            ),
            models.CheckConstraint(
                condition=(Q(txn_type="REVERSAL") & Q(reverses__isnull=False))
                | (~Q(txn_type="REVERSAL") & Q(reverses__isnull=True)),
                name="inventory_txn_reversal_link",
            ),
            models.CheckConstraint(
                condition=~Q(reverses=F("id")) & ~Q(reversed_by=F("id")), name="inventory_txn_not_self_reversed"
            ),
            # A transaction is reversed once: one reversal per original.
            models.UniqueConstraint(
                fields=["reverses"], condition=Q(reverses__isnull=False), name="inventory_txn_one_reversal"
            ),
        ]
        indexes = [
            models.Index(fields=["organization", "warehouse", "state", "posted_at"], name="inv_txn_wh_state_idx"),
            models.Index(fields=["organization", "source_doc_type", "source_doc_id"], name="inv_txn_source_idx"),
            models.Index(
                fields=["organization", "idempotency_key"],
                condition=~Q(idempotency_key=""),
                name="inv_txn_idem_idx",
            ),
        ]

    def __str__(self) -> str:
        return self.number

    def _stored_state(self) -> str | None:
        return InventoryTransaction.objects.filter(pk=self.pk).values_list("state", flat=True).first()

    def save(self, *args: Any, **kwargs: Any) -> None:
        was = None if self._state.adding else self._stored_state()
        reversing = was == TransactionState.POSTED and self.state == TransactionState.REVERSED
        if was not in (None, TransactionState.DRAFT) and not reversing:
            refuse("A posted, reversed or cancelled transaction")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        if self._stored_state() not in (None, TransactionState.DRAFT):
            refuse("A posted, reversed or cancelled transaction")
        return super().delete(*args, **kwargs)


class TransactionLine(BaseModel, OrgOwnedModel):
    txn = models.ForeignKey(InventoryTransaction, on_delete=models.PROTECT, related_name="lines")
    line_no = models.PositiveIntegerField()
    item = models.ForeignKey("masterdata.Item", on_delete=models.PROTECT, related_name="+")
    lot = models.ForeignKey("inventory.InventoryLot", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    unit = models.ForeignKey(
        "inventory.InventoryUnit", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    from_location = models.ForeignKey(
        "warehouses.Location", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    to_location = models.ForeignKey(
        "warehouses.Location", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    from_status = models.ForeignKey(
        "inventory.InventoryStatus", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    to_status = models.ForeignKey(
        "inventory.InventoryStatus", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    # CR-101: the pool and grade moved from; `to_*` only when they change (None: the same)
    pool = models.ForeignKey("inventory.StockPool", on_delete=models.PROTECT, related_name="+")
    grade = models.ForeignKey("inventory.StockGrade", on_delete=models.PROTECT, related_name="+")
    to_pool = models.ForeignKey(
        "inventory.StockPool", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    to_grade = models.ForeignKey(
        "inventory.StockGrade", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    qty = models.DecimalField(max_digits=18, decimal_places=6)  # as entered, in `uom`
    uom = models.ForeignKey("masterdata.UOM", on_delete=models.PROTECT, related_name="+")
    base_qty = models.DecimalField(max_digits=18, decimal_places=6)  # in the item's base unit: what the ledger stores
    unit_cost = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    remarks = models.CharField(max_length=500, blank=True, default="")
    # added by the posting service for a unit that moved because the one it is inside did (5.4)
    cascaded = models.BooleanField(default=False, db_default=False)

    class Meta:
        ordering = ["txn_id", "line_no"]
        constraints = [
            models.UniqueConstraint(fields=["txn", "line_no"], name="inventory_line_txn_no_uniq"),
            models.CheckConstraint(condition=Q(qty__gt=0), name="inventory_line_qty_positive"),
            models.CheckConstraint(condition=Q(base_qty__gt=0), name="inventory_line_base_qty_positive"),
            models.CheckConstraint(
                condition=Q(unit_cost__isnull=True) | Q(unit_cost__gte=0), name="inventory_line_cost_not_negative"
            ),
        ]
        indexes = [models.Index(fields=["organization", "item"], name="inv_line_org_item_idx")]

    def save(self, *args: Any, **kwargs: Any) -> None:
        if self.txn.state != TransactionState.DRAFT:
            raise LedgerImmutableError("The lines of a posted, reversed or cancelled transaction are never changed.")
        super().save(*args, **kwargs)
