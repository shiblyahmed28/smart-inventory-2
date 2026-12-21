"""The standard roles of docs/REQUIREMENTS.md §4, as editable templates. Each organization gets its own copy.

Permission codes that no app has registered yet (later phases) are skipped when the role is created and added by a later
`seed_demo` run while the role is still `is_customized=False`. "*" means every registered permission.
Starter sets: administrators edit them in the role editor.
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import ScopeType


@dataclass(frozen=True)
class RoleTemplate:
    code: str
    name_en: str
    name_bn: str
    scope: str
    permissions: tuple[str, ...]


_STOCK_OPS = (
    "inventory.stock.view", "inventory.stock_in.post", "inventory.stock_out.post", "inventory.return.post",
    "inventory.status.change", "inventory.pool.move",
    "inventory.transfer.create", "inventory.transfer.dispatch", "inventory.transfer.receive",
    "identification.label.print", "identification.identifier.manage", "inventory.mass_stock_in.post",
    "inventory.mass_stock_out.post", "ops.putaway.manage", "ops.gatepass.create", "files.attachment.view",
    "files.attachment.upload",
)  # fmt: skip

TEMPLATES: tuple[RoleTemplate, ...] = (
    RoleTemplate("ORG_ADMIN", "Organization Admin", "প্রতিষ্ঠান অ্যাডমিন", ScopeType.ORGANIZATION, ("*",)),
    RoleTemplate(
        "STORE_INCHARGE", "Store In-Charge", "স্টোর ইনচার্জ", ScopeType.WAREHOUSES,
        (
            *_STOCK_OPS, "inventory.adjustment.post", "inventory.transaction.reverse", "inventory.reservation.manage",
            "inventory.transfer.approve", "inventory.reorder.acknowledge",
            "warehouses.warehouse.view", "warehouses.location.manage",
            "warehouses.policy.manage",
            "masterdata.item.view", "analytics.dashboard.view", "analytics.report.view", "analytics.report.export",
            "analytics.snapshot.view",
            "workflow.requisition.view", "workflow.requisition.approve", "workflow.requisition.issue",
            "workflow.custody.manage",
            "ops.audit.create", "ops.audit.approve", "ops.gatepass.approve", "ops.gatepass.verify",
            "users.user.view", "users.employee.view",
        ),
    ),
    RoleTemplate(
        "STORE_KEEPER", "Store Keeper", "স্টোর কিপার", ScopeType.WAREHOUSES,
        (
            *_STOCK_OPS, "warehouses.warehouse.view", "masterdata.item.view", "analytics.dashboard.view",
            "workflow.requisition.view", "workflow.requisition.issue", "users.employee.view",
        ),
    ),
    RoleTemplate(
        "STORE_WORKER", "Store Worker", "স্টোর কর্মী", ScopeType.WAREHOUSES,
        (
            "inventory.stock.view", "ops.putaway.manage", "ops.audit.perform", "masterdata.item.view",
            "identification.label.print",
        ),
    ),
    RoleTemplate(
        "SUPERVISOR", "Supervisor", "সুপারভাইজার", ScopeType.WAREHOUSES,
        (
            "inventory.stock.view", "warehouses.warehouse.view", "masterdata.item.view", "analytics.dashboard.view",
            "analytics.report.view", "analytics.report.export", "workflow.requisition.view",
            "workflow.requisition.view_all", "workflow.requisition.approve", "users.employee.view",
        ),
    ),
    RoleTemplate(
        "APPROVER", "Approver", "অনুমোদনকারী", ScopeType.ORG_UNIT,
        (
            "workflow.requisition.view", "workflow.requisition.approve", "procurement.pr.approve",
            "analytics.dashboard.view",
        ),
    ),
    RoleTemplate(
        "REQUISITIONER", "Requisitioner", "রিকুইজিশনকারী", ScopeType.ORG_UNIT,
        (
            "workflow.requisition.create", "workflow.requisition.view", "masterdata.item.view",
            "analytics.dashboard.view", "files.attachment.view", "files.attachment.upload",
        ),
    ),
    RoleTemplate(
        "AUDITOR", "Auditor", "অডিটর", ScopeType.WAREHOUSES,
        (
            "ops.audit.create", "ops.audit.perform", "inventory.stock.view", "masterdata.item.view",
            "analytics.report.view", "audit.log.view",
        ),
    ),
    RoleTemplate(
        "MANAGEMENT", "Management", "ব্যবস্থাপনা", ScopeType.ORGANIZATION,
        (
            "analytics.dashboard.management_view", "analytics.dashboard.view", "analytics.report.view",
            "analytics.report.export", "analytics.snapshot.view", "inventory.stock.view", "inventory.stock.view_value",
            "warehouses.warehouse.view",
        ),
    ),
    RoleTemplate("GATE_GUARD", "Gate Guard", "গেট গার্ড", ScopeType.WAREHOUSES, ("ops.gatepass.verify",)),
)  # fmt: skip
