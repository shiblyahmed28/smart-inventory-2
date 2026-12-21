"""Authorization matrix across the seeded demo roles: every API route and method x every demo user.

`REQUIRES` is the expected table (hand written, not derived from the code under test): the permission each route needs.
`HELD` says what each demo user holds (docs/MANUALS.md roles; only permissions that exist yet). A user who lacks the
code gets exactly 403 `permission_denied`; a user who holds it gets anything but 401/403/5xx (400/404/409 for the empty
or unknown objects used here). A new route fails `test_every_route_is_in_the_table` until it is added.
"""

from __future__ import annotations

import re
import uuid
from io import StringIO

import pytest
from django.core.management import call_command
from django.urls import URLPattern, URLResolver, get_resolver

from core.accounts.models import User
from core.organizations.models import Organization
from core.organizations.tests.fixtures import client_for
from core.rbac import registry

pytestmark = pytest.mark.django_db

SNV = "analytics.snapshot.view"
SEARCH = ("masterdata.item.view", "inventory.stock.view", "warehouses.warehouse.view")
AUTH, MEMBER, SUPER = "auth", "member", "super"  # signed in / any member of the organization / super admin only
UNIT, ORG = "orgs.unit.manage", "orgs.organization.manage"
UV, UC, UE, UD, UR = (f"users.user.{a}" for a in ("view", "create", "edit", "deactivate", "reset_password"))
EV, EM = "users.employee.view", "users.employee.manage"
RV, RC, RE, RA = "rbac.role.view", "rbac.role.create", "rbac.role.edit", "rbac.assignment.manage"
AL, LH, FL = "audit.log.view", "audit.login.view", "users.session.force_logout"
FV, FU = "files.attachment.view", "files.attachment.upload"
SV, SM = "settings.config.view", "settings.config.manage"
NR, SE = "notifications.rule.manage", "settings.email.manage"
MV, MU, MC = "masterdata.item.view", "masterdata.uom.manage", "masterdata.category.manage"
IC, IE, CF = "masterdata.item.create", "masterdata.item.edit", "masterdata.customfield.manage"
IR = "imports.job.run"
SUV, SUM, PM = "masterdata.supplier.view", "masterdata.supplier.manage", "masterdata.party.manage"
WV, WC, WE = "warehouses.warehouse.view", "warehouses.warehouse.create", "warehouses.warehouse.edit"
LM = "warehouses.location.manage"
WP = "warehouses.policy.manage"
VV = "inventory.stock.view_value"
STV = "inventory.stock.view"
STI = "inventory.stock_in.post"
STO = "inventory.stock_out.post"
RTN = "inventory.return.post"
ADJ = "inventory.adjustment.post"
STC = "inventory.status.change"
PMV, PLM = "inventory.pool.move", "inventory.pool.manage"
IDM = "identification.identifier.manage"
LBL = "identification.label.print"
LTM = "identification.template.manage"
IPM = "identification.policy.manage"
MSI = "inventory.mass_stock_in.post"
MSO = "inventory.mass_stock_out.post"
REV = "inventory.transaction.reverse"
TRC = "inventory.transfer.create"
TRA = "inventory.transfer.approve"
TRD = "inventory.transfer.dispatch"
TRR = "inventory.transfer.receive"
RSV = "inventory.reservation.manage"
RAK = "inventory.reorder.acknowledge"
DBV = "analytics.dashboard.view"
DBM = "analytics.dashboard.management_view"
DBA = "analytics.dashboard.manage"
RPV, RPX, RPM = "analytics.report.view", "analytics.report.export", "analytics.report.manage"

WFM = "workflow.approval.manage"
RQV, RQC, ENT = "workflow.requisition.view", "workflow.requisition.create", "workflow.entitlement.manage"
RQI = "workflow.requisition.issue"
CM = "workflow.custody.manage"
CC = "workflow.custody.clearance"
RQA = "workflow.requisition.approve"

REQUIRES: dict[tuple[str, str], str | tuple[str, ...]] = {
    ("api/v1/requisitions/<uuid:pk>/issue/", "post"): RQI,
    ("api/v1/requisitions/<uuid:pk>/reserve/", "post"): RQI,
    ("api/v1/requisitions/<uuid:pk>/handover-code/", "post"): RQI,
    ("api/v1/requisitions/<uuid:pk>/handover/", "post"): RQV,
    ("api/v1/requisitions/<uuid:pk>/slot/", "post"): RQV,
    ("api/v1/requisitions/<uuid:pk>/note/", "get"): RQV,
    ("api/v1/collection-slots/", "get"): RQV,
    ("api/v1/collection-slots/", "post"): RQI,
    ("api/v1/collection-slots/<uuid:pk>/", "delete"): RQI,
    ("api/v1/custody/", "get"): CM,
    ("api/v1/custody/clearance/", "get"): CC,
    ("api/v1/custody/mine/", "get"): MEMBER,
    ("api/v1/custody/<uuid:pk>/", "get"): CM,
    ("api/v1/custody/<uuid:pk>/transfer/", "post"): CM,
    ("api/v1/custody/<uuid:pk>/write-off/", "post"): CM,
    ("api/v1/requisitions/", "get"): RQV,
    ("api/v1/requisitions/stores/", "get"): RQV,
    ("api/v1/requisitions/<uuid:pk>/quantities/", "post"): RQA,
    ("api/v1/requisitions/", "post"): RQC,
    ("api/v1/requisitions/<uuid:pk>/", "get"): RQV,
    ("api/v1/requisitions/<uuid:pk>/", "patch"): RQC,
    ("api/v1/requisitions/<uuid:pk>/submit/", "post"): RQC,
    ("api/v1/requisitions/<uuid:pk>/cancel/", "post"): RQC,
    ("api/v1/entitlements/", "get"): ENT,
    ("api/v1/entitlements/", "post"): ENT,
    ("api/v1/entitlements/<uuid:pk>/", "get"): ENT,
    ("api/v1/entitlements/<uuid:pk>/", "patch"): ENT,
    ("api/v1/entitlements/<uuid:pk>/", "delete"): ENT,
    ("api/v1/entitlements/<uuid:pk>/reactivate/", "post"): ENT,
    ("api/v1/approval-workflows/", "get"): WFM,
    ("api/v1/approval-workflows/", "post"): WFM,
    ("api/v1/approval-workflows/<uuid:pk>/", "get"): WFM,
    ("api/v1/approval-workflows/<uuid:pk>/", "patch"): WFM,
    ("api/v1/approval-workflows/<uuid:pk>/", "delete"): WFM,
    ("api/v1/approval-workflows/<uuid:pk>/reactivate/", "post"): WFM,
    ("api/v1/approvals/", "post"): MEMBER,
    ("api/v1/approvals/inbox/", "get"): MEMBER,
    ("api/v1/approvals/document/", "get"): MEMBER,
    ("api/v1/approval-workflows/preview/", "post"): WFM,
    ("api/v1/approval-workflows/resolvers/", "get"): WFM,
    ("api/v1/approvals/<uuid:pk>/", "get"): MEMBER,
    ("api/v1/approvals/<uuid:pk>/act/", "post"): MEMBER,
    ("api/v1/approvals/<uuid:pk>/delegates/", "get"): MEMBER,
    ("api/v1/me/", "get"): AUTH,
    ("api/v1/me/preferences/", "get"): AUTH,
    ("api/v1/me/preferences/", "patch"): AUTH,
    ("api/v1/me/sessions/", "get"): AUTH,
    ("api/v1/me/sessions/<uuid:pk>/end/", "post"): AUTH,
    ("api/v1/me/login-events/", "get"): AUTH,
    ("api/v1/audit-logs/", "get"): AL,
    ("api/v1/audit-logs/<uuid:pk>/", "get"): AL,
    ("api/v1/login-events/", "get"): LH,
    ("api/v1/sessions/", "get"): FL,
    ("api/v1/sessions/<uuid:pk>/force-logout/", "post"): FL,
    ("api/v1/users/<uuid:pk>/force-logout/", "post"): FL,
    ("api/v1/attachments/", "get"): FV,
    ("api/v1/organization-logo/", "get"): MEMBER,
    ("api/v1/organization-logo/", "put"): ORG,
    ("api/v1/organization-logo/", "delete"): ORG,
    ("api/v1/display-settings/", "get"): MEMBER,
    ("api/v1/attachments/", "post"): FU,
    ("api/v1/attachments/<uuid:pk>/", "get"): FV,
    ("api/v1/attachments/<uuid:pk>/download-url/", "get"): FV,
    ("api/v1/settings/", "get"): SV,
    ("api/v1/settings/<str:key>/", "get"): SV,
    ("api/v1/settings/<str:key>/", "put"): SM,
    ("api/v1/feature-flags/", "get"): MEMBER,
    ("api/v1/feature-flags/<str:key>/", "put"): SM,
    ("api/v1/terminology/", "get"): MEMBER,
    ("api/v1/terminology/", "post"): SM,
    ("api/v1/terminology/<uuid:pk>/", "get"): MEMBER,
    ("api/v1/terminology/<uuid:pk>/", "patch"): SM,
    ("api/v1/terminology/<uuid:pk>/", "delete"): SM,
    ("api/v1/number-series/", "get"): SV,
    ("api/v1/number-series/", "post"): SM,
    ("api/v1/number-series/<uuid:pk>/", "get"): SV,
    ("api/v1/number-series/<uuid:pk>/", "patch"): SM,
    ("api/v1/notifications/", "get"): MEMBER,
    ("api/v1/notifications/unread-count/", "get"): MEMBER,
    ("api/v1/notifications/read-all/", "post"): MEMBER,
    ("api/v1/notifications/<uuid:pk>/read/", "post"): MEMBER,
    ("api/v1/event-types/", "get"): NR,
    ("api/v1/notification-rules/", "get"): NR,
    ("api/v1/notification-rules/", "post"): NR,
    ("api/v1/notification-rules/<uuid:pk>/", "get"): NR,
    ("api/v1/notification-rules/<uuid:pk>/", "patch"): NR,
    ("api/v1/notification-rules/<uuid:pk>/", "delete"): NR,
    ("api/v1/notification-rules/<uuid:pk>/reactivate/", "post"): NR,
    ("api/v1/notification-templates/", "get"): NR,
    ("api/v1/notification-templates/", "post"): NR,
    ("api/v1/notification-templates/preview/", "post"): NR,
    ("api/v1/notification-templates/<uuid:pk>/", "get"): NR,
    ("api/v1/notification-templates/<uuid:pk>/", "patch"): NR,
    ("api/v1/notification-templates/<uuid:pk>/", "delete"): NR,
    ("api/v1/notification-deliveries/", "get"): NR,
    ("api/v1/notification-deliveries/<uuid:pk>/", "get"): NR,
    ("api/v1/email-config/", "get"): SE,
    ("api/v1/email-config/", "put"): SE,
    ("api/v1/email-config/test/", "post"): SE,
    ("api/v1/uoms/", "get"): MV,
    ("api/v1/uoms/", "post"): MU,
    ("api/v1/uoms/<uuid:pk>/", "get"): MV,
    ("api/v1/uoms/<uuid:pk>/", "patch"): MU,
    ("api/v1/uoms/<uuid:pk>/", "delete"): MU,
    ("api/v1/uoms/<uuid:pk>/reactivate/", "post"): MU,
    ("api/v1/uom-conversions/", "get"): MV,
    ("api/v1/uom-conversions/", "post"): MU,
    ("api/v1/uom-conversions/<uuid:pk>/", "get"): MV,
    ("api/v1/uom-conversions/<uuid:pk>/", "patch"): MU,
    ("api/v1/uom-conversions/<uuid:pk>/", "delete"): MU,
    ("api/v1/uom-conversions/<uuid:pk>/reactivate/", "post"): MU,
    ("api/v1/categories/", "get"): MV,
    ("api/v1/categories/", "post"): MC,
    ("api/v1/categories/<uuid:pk>/", "get"): MV,
    ("api/v1/categories/<uuid:pk>/", "patch"): MC,
    ("api/v1/categories/<uuid:pk>/", "delete"): MC,
    ("api/v1/categories/<uuid:pk>/reactivate/", "post"): MC,
    ("api/v1/item-types/", "get"): MV,
    ("api/v1/item-types/", "post"): MC,
    ("api/v1/item-types/<uuid:pk>/", "get"): MV,
    ("api/v1/item-types/<uuid:pk>/", "patch"): MC,
    ("api/v1/item-types/<uuid:pk>/", "delete"): MC,
    ("api/v1/item-types/<uuid:pk>/reactivate/", "post"): MC,
    ("api/v1/brands/", "get"): MV,
    ("api/v1/brands/", "post"): MC,
    ("api/v1/brands/<uuid:pk>/", "get"): MV,
    ("api/v1/brands/<uuid:pk>/", "patch"): MC,
    ("api/v1/brands/<uuid:pk>/", "delete"): MC,
    ("api/v1/brands/<uuid:pk>/reactivate/", "post"): MC,
    ("api/v1/manufacturers/", "get"): MV,
    ("api/v1/manufacturers/", "post"): MC,
    ("api/v1/manufacturers/<uuid:pk>/", "get"): MV,
    ("api/v1/manufacturers/<uuid:pk>/", "patch"): MC,
    ("api/v1/manufacturers/<uuid:pk>/", "delete"): MC,
    ("api/v1/manufacturers/<uuid:pk>/reactivate/", "post"): MC,
    ("api/v1/items/", "get"): MV,
    ("api/v1/items/", "post"): IC,
    ("api/v1/items/<uuid:pk>/", "get"): MV,
    ("api/v1/items/<uuid:pk>/", "patch"): IE,
    ("api/v1/items/<uuid:pk>/", "delete"): IE,
    ("api/v1/items/<uuid:pk>/reactivate/", "post"): IE,
    ("api/v1/custom-fields/", "get"): MV,
    ("api/v1/custom-fields/", "post"): CF,
    ("api/v1/custom-fields/<uuid:pk>/", "get"): MV,
    ("api/v1/custom-fields/<uuid:pk>/", "patch"): CF,
    ("api/v1/custom-fields/<uuid:pk>/", "delete"): CF,
    ("api/v1/custom-fields/<uuid:pk>/reactivate/", "post"): CF,
    ("api/v1/suppliers/", "get"): SUV,
    ("api/v1/suppliers/", "post"): SUM,
    ("api/v1/suppliers/<uuid:pk>/", "get"): SUV,
    ("api/v1/suppliers/<uuid:pk>/", "patch"): SUM,
    ("api/v1/suppliers/<uuid:pk>/", "delete"): SUM,
    ("api/v1/suppliers/<uuid:pk>/reactivate/", "post"): SUM,
    ("api/v1/parties/", "get"): MV,
    ("api/v1/parties/", "post"): PM,
    ("api/v1/parties/<uuid:pk>/", "get"): MV,
    ("api/v1/parties/<uuid:pk>/", "patch"): PM,
    ("api/v1/parties/<uuid:pk>/", "delete"): PM,
    ("api/v1/parties/<uuid:pk>/reactivate/", "post"): PM,
    ("api/v1/categories/tree/", "get"): MV,
    ("api/v1/categories/<uuid:pk>/move/", "post"): MC,
    ("api/v1/import-entities/", "get"): IR,
    ("api/v1/import-templates/<str:entity>/", "get"): IR,
    ("api/v1/import-exports/<str:entity>/", "get"): IR,
    ("api/v1/import-jobs/", "get"): IR,
    ("api/v1/import-jobs/", "post"): IR,
    ("api/v1/import-jobs/<uuid:pk>/", "get"): IR,
    ("api/v1/import-jobs/<uuid:pk>/rows/", "get"): IR,
    ("api/v1/import-jobs/<uuid:pk>/commit/", "post"): IR,
    ("api/v1/import-jobs/<uuid:pk>/discard/", "post"): IR,
    ("api/v1/import-jobs/<uuid:pk>/error-file/", "get"): IR,
    ("api/v1/warehouses/", "get"): WV,
    ("api/v1/warehouses/", "post"): WC,
    ("api/v1/warehouses/<uuid:pk>/", "get"): WV,
    ("api/v1/warehouses/<uuid:pk>/", "patch"): WE,
    ("api/v1/warehouses/<uuid:pk>/", "delete"): WE,
    ("api/v1/warehouses/<uuid:pk>/reactivate/", "post"): WE,
    ("api/v1/warehouses/<uuid:pk>/locations/", "get"): WV,
    ("api/v1/warehouses/<uuid:pk>/team/", "get"): WV,
    ("api/v1/item-warehouse-policies/", "get"): WV,
    ("api/v1/item-warehouse-policies/", "post"): WP,
    ("api/v1/item-warehouse-policies/<uuid:pk>/", "get"): WV,
    ("api/v1/item-warehouse-policies/<uuid:pk>/", "patch"): WP,
    ("api/v1/item-warehouse-policies/<uuid:pk>/", "delete"): WP,
    ("api/v1/item-type-warehouse-rules/", "get"): WV,
    ("api/v1/item-type-warehouse-rules/", "post"): WP,
    ("api/v1/item-type-warehouse-rules/<uuid:pk>/", "get"): WV,
    ("api/v1/item-type-warehouse-rules/<uuid:pk>/", "patch"): WP,
    ("api/v1/item-type-warehouse-rules/<uuid:pk>/", "delete"): WP,
    ("api/v1/locations/", "get"): WV,
    ("api/v1/locations/", "post"): LM,
    ("api/v1/locations/bulk/", "post"): LM,
    ("api/v1/locations/<uuid:pk>/", "get"): WV,
    ("api/v1/locations/<uuid:pk>/", "patch"): LM,
    ("api/v1/locations/<uuid:pk>/", "delete"): LM,
    ("api/v1/locations/<uuid:pk>/reactivate/", "post"): LM,
    ("api/v1/locations/<uuid:pk>/move/", "post"): LM,
    ("api/v1/opening-stock/", "post"): "inventory.opening.post",
    ("api/v1/stock-in/", "get"): STV,
    ("api/v1/stock-in/", "post"): STI,
    ("api/v1/stock-in/<uuid:pk>/", "get"): STV,
    ("api/v1/stock-in/<uuid:pk>/", "patch"): STI,
    ("api/v1/stock-in/<uuid:pk>/", "delete"): STI,
    ("api/v1/stock-in/<uuid:pk>/post/", "post"): STI,
    ("api/v1/stock-out/", "get"): STV,
    ("api/v1/stock-out/", "post"): STO,
    ("api/v1/stock-out/<uuid:pk>/", "get"): STV,
    ("api/v1/stock-out/<uuid:pk>/", "patch"): STO,
    ("api/v1/stock-out/<uuid:pk>/", "delete"): STO,
    ("api/v1/stock-out/<uuid:pk>/post/", "post"): STO,
    ("api/v1/returns/", "get"): STV,
    ("api/v1/returns/", "post"): RTN,
    ("api/v1/returns/<uuid:pk>/", "get"): STV,
    ("api/v1/returns/<uuid:pk>/", "patch"): RTN,
    ("api/v1/returns/<uuid:pk>/", "delete"): RTN,
    ("api/v1/returns/<uuid:pk>/post/", "post"): RTN,
    ("api/v1/adjustments/", "get"): STV,
    ("api/v1/adjustments/", "post"): ADJ,
    ("api/v1/adjustments/<uuid:pk>/", "get"): STV,
    ("api/v1/adjustments/<uuid:pk>/", "patch"): ADJ,
    ("api/v1/adjustments/<uuid:pk>/", "delete"): ADJ,
    ("api/v1/adjustments/<uuid:pk>/post/", "post"): ADJ,
    ("api/v1/status-changes/", "get"): STV,
    ("api/v1/status-changes/", "post"): STC,
    ("api/v1/status-changes/<uuid:pk>/", "get"): STV,
    ("api/v1/status-changes/<uuid:pk>/", "patch"): STC,
    ("api/v1/status-changes/<uuid:pk>/", "delete"): STC,
    ("api/v1/status-changes/<uuid:pk>/post/", "post"): STC,
    ("api/v1/returns/<uuid:pk>/inspect/", "post"): RTN,
    ("api/v1/inventory-statuses/", "get"): STV,
    ("api/v1/adjustment-reasons/", "get"): STV,
    ("api/v1/items/<uuid:pk>/pools/", "get"): STV,
    ("api/v1/items/<uuid:pk>/pools/", "put"): PLM,
    ("api/v1/pool-moves/", "get"): STV,
    ("api/v1/pool-moves/", "post"): PMV,
    ("api/v1/pool-moves/<uuid:pk>/", "get"): STV,
    ("api/v1/pool-moves/<uuid:pk>/", "patch"): PMV,
    ("api/v1/pool-moves/<uuid:pk>/", "delete"): PMV,
    ("api/v1/pool-moves/<uuid:pk>/post/", "post"): PMV,
    ("api/v1/stock-pools/", "get"): STV,
    ("api/v1/stock-pools/", "post"): PLM,
    ("api/v1/stock-pools/<uuid:pk>/", "get"): STV,
    ("api/v1/stock-pools/<uuid:pk>/", "patch"): PLM,
    ("api/v1/stock-pools/<uuid:pk>/", "delete"): PLM,
    ("api/v1/stock-pools/<uuid:pk>/reactivate/", "post"): PLM,
    ("api/v1/stock-grades/", "get"): STV,
    ("api/v1/stock-grades/", "post"): PLM,
    ("api/v1/stock-grades/<uuid:pk>/", "get"): STV,
    ("api/v1/stock-grades/<uuid:pk>/", "patch"): PLM,
    ("api/v1/stock-grades/<uuid:pk>/", "delete"): PLM,
    ("api/v1/stock-grades/<uuid:pk>/reactivate/", "post"): PLM,
    ("api/v1/location-usage/", "get"): STV,
    ("api/v1/stock-transfers/", "get"): STV,
    ("api/v1/stock-transfers/", "post"): TRC,
    ("api/v1/stock-transfers/in-transit/", "get"): STV,
    ("api/v1/stock-transfers/destinations/", "get"): TRC,
    ("api/v1/stock-transfers/<uuid:pk>/", "get"): STV,
    ("api/v1/stock-transfers/<uuid:pk>/", "patch"): TRC,
    ("api/v1/stock-transfers/<uuid:pk>/approve/", "post"): TRA,
    ("api/v1/stock-transfers/<uuid:pk>/dispatch/", "post"): TRD,
    ("api/v1/stock-transfers/<uuid:pk>/receive/", "post"): TRR,
    ("api/v1/stock-transfers/<uuid:pk>/resolve-discrepancy/", "post"): TRA,
    ("api/v1/stock-transfers/<uuid:pk>/cancel/", "post"): TRC,
    ("api/v1/reorder-events/", "get"): STV,
    ("api/v1/reorder-events/<uuid:pk>/acknowledge/", "post"): RAK,
    ("api/v1/reservations/", "get"): STV,
    ("api/v1/reservations/", "post"): RSV,
    ("api/v1/reservations/<uuid:pk>/release/", "post"): RSV,
    ("api/v1/item-valuations/", "get"): VV,
    ("api/v1/item-valuations/<uuid:pk>/", "get"): VV,
    ("api/v1/stock/", "get"): STV,
    ("api/v1/stock/available/", "get"): STV,
    ("api/v1/movements/", "get"): STV,
    ("api/v1/items/<uuid:pk>/bin-card/", "get"): STV,
    ("api/v1/transactions/", "get"): STV,
    ("api/v1/transactions/<uuid:pk>/", "get"): STV,
    ("api/v1/transactions/<uuid:pk>/reverse/", "post"): REV,
    ("api/v1/lots/", "get"): STV,
    ("api/v1/lots/", "post"): STI,
    ("api/v1/lots/<uuid:pk>/", "get"): STV,
    ("api/v1/lots/<uuid:pk>/", "patch"): STI,
    ("api/v1/units/", "get"): STV,
    ("api/v1/units/<uuid:pk>/", "get"): STV,
    ("api/v1/units/<uuid:pk>/children/", "get"): STV,
    ("api/v1/units/<uuid:pk>/history/", "get"): STV,
    ("api/v1/units/<uuid:pk>/attach/", "post"): STI,
    ("api/v1/units/<uuid:pk>/detach/", "post"): STI,
    ("api/v1/label-templates/", "get"): LBL,
    ("api/v1/label-templates/", "post"): LTM,
    ("api/v1/label-templates/<uuid:pk>/", "get"): LBL,
    ("api/v1/label-templates/<uuid:pk>/", "patch"): LTM,
    ("api/v1/labels/print/", "post"): LBL,
    ("api/v1/scan/resolve/", "post"): STV,
    ("api/v1/mass-stock-in/", "get"): MSI,
    ("api/v1/mass-stock-in/", "post"): MSI,
    ("api/v1/mass-stock-in/<uuid:pk>/", "get"): MSI,
    ("api/v1/mass-stock-in/<uuid:pk>/", "patch"): MSI,
    ("api/v1/mass-stock-in/<uuid:pk>/", "delete"): MSI,
    ("api/v1/mass-stock-in/<uuid:pk>/scans/", "post"): MSI,
    ("api/v1/mass-stock-in/<uuid:pk>/lines/<uuid:line_id>/", "delete"): MSI,
    ("api/v1/mass-stock-in/<uuid:pk>/post/", "post"): MSI,
    ("api/v1/mass-stock-in/<uuid:pk>/lines/<uuid:line_id>/", "patch"): MSI,
    ("api/v1/mass-stock-out/", "get"): MSO,
    ("api/v1/mass-stock-out/", "post"): MSO,
    ("api/v1/mass-stock-out/<uuid:pk>/", "get"): MSO,
    ("api/v1/mass-stock-out/<uuid:pk>/", "patch"): MSO,
    ("api/v1/mass-stock-out/<uuid:pk>/", "delete"): MSO,
    ("api/v1/mass-stock-out/<uuid:pk>/scans/", "post"): MSO,
    ("api/v1/mass-stock-out/<uuid:pk>/lines/<uuid:line_id>/", "delete"): MSO,
    ("api/v1/mass-stock-out/<uuid:pk>/post/", "post"): MSO,
    ("api/v1/identification-policies/", "get"): IPM,
    ("api/v1/identification-policies/", "post"): IPM,
    ("api/v1/identification-policies/<uuid:pk>/", "delete"): IPM,
    ("api/v1/labels/preview/", "post"): LBL,
    ("api/v1/dashboards/", "get"): DBV,
    # an unknown dashboard or widget code is a 404 for any member; the known ones are in apps/analytics/tests
    ("api/v1/dashboards/<str:code>/layout/", "patch"): MEMBER,
    ("api/v1/dashboards/<str:code>/layout/", "delete"): MEMBER,
    ("api/v1/dashboards/<str:code>/role-layout/", "patch"): DBA,
    ("api/v1/dashboard-widgets/<str:code>/data/", "get"): MEMBER,
    ("api/v1/labels/jobs/", "get"): LBL,
    ("api/v1/identifiers/", "get"): STV,
    ("api/v1/identifiers/", "post"): IDM,
    ("api/v1/identifiers/<uuid:pk>/", "get"): STV,
    ("api/v1/identifiers/<uuid:pk>/deactivate/", "post"): IDM,
    ("api/v1/location-levels/", "get"): WV,
    ("api/v1/location-levels/", "put"): LM,
    ("api/v1/organizations/", "get"): AUTH,
    ("api/v1/organizations/", "post"): SUPER,
    ("api/v1/organizations/<uuid:pk>/", "get"): AUTH,
    ("api/v1/organizations/<uuid:pk>/", "patch"): AUTH,  # the object decides (404 for an unseen one)
    ("api/v1/organizations/<uuid:pk>/", "delete"): AUTH,
    ("api/v1/organizations/<uuid:pk>/reactivate/", "post"): AUTH,  # the object decides (404 for an unseen one)
    ("api/v1/org-units/tree/", "get"): MEMBER,
    ("api/v1/org-units/", "get"): MEMBER,
    ("api/v1/org-units/", "post"): UNIT,
    ("api/v1/org-units/<uuid:pk>/", "get"): MEMBER,
    ("api/v1/org-units/<uuid:pk>/", "patch"): UNIT,
    ("api/v1/org-units/<uuid:pk>/", "delete"): UNIT,
    ("api/v1/org-units/<uuid:pk>/move/", "post"): UNIT,
    ("api/v1/org-units/<uuid:pk>/reactivate/", "post"): UNIT,
    ("api/v1/cost-centres/", "get"): MEMBER,
    ("api/v1/cost-centres/", "post"): UNIT,
    ("api/v1/cost-centres/<uuid:pk>/", "get"): MEMBER,
    ("api/v1/cost-centres/<uuid:pk>/", "patch"): UNIT,
    ("api/v1/cost-centres/<uuid:pk>/", "delete"): UNIT,
    ("api/v1/cost-centres/<uuid:pk>/reactivate/", "post"): UNIT,
    ("api/v1/fiscal-years/", "get"): MEMBER,
    ("api/v1/fiscal-years/", "post"): ORG,
    ("api/v1/fiscal-years/<uuid:pk>/", "get"): MEMBER,
    ("api/v1/memberships/", "get"): UV,
    ("api/v1/memberships/", "post"): UE,
    ("api/v1/memberships/<uuid:pk>/", "get"): UV,
    ("api/v1/memberships/<uuid:pk>/", "patch"): UE,
    ("api/v1/memberships/<uuid:pk>/", "delete"): UE,
    ("api/v1/memberships/<uuid:pk>/reactivate/", "post"): UE,
    ("api/v1/users/", "get"): UV,
    ("api/v1/users/", "post"): UC,
    ("api/v1/users/<uuid:pk>/", "get"): UV,
    ("api/v1/users/<uuid:pk>/", "patch"): UE,
    ("api/v1/users/<uuid:pk>/effective-access/", "get"): UV,
    ("api/v1/users/<uuid:pk>/deactivate/", "post"): UD,
    ("api/v1/users/<uuid:pk>/reactivate/", "post"): UD,
    ("api/v1/users/<uuid:pk>/reset-password/", "post"): UR,
    ("api/v1/employees/", "get"): EV,
    ("api/v1/employees/", "post"): EM,
    ("api/v1/employees/<uuid:pk>/", "get"): EV,
    ("api/v1/employees/<uuid:pk>/", "patch"): EM,
    ("api/v1/employees/<uuid:pk>/", "delete"): EM,
    ("api/v1/employees/<uuid:pk>/reactivate/", "post"): EM,
    ("api/v1/permissions/", "get"): RV,
    ("api/v1/roles/", "get"): RV,
    ("api/v1/roles/", "post"): RC,
    ("api/v1/roles/<uuid:pk>/", "get"): RV,
    ("api/v1/roles/<uuid:pk>/", "patch"): RE,
    ("api/v1/roles/<uuid:pk>/", "delete"): RE,
    ("api/v1/roles/<uuid:pk>/reactivate/", "post"): RE,
    ("api/v1/roles/<uuid:pk>/permissions/", "get"): RV,
    ("api/v1/roles/<uuid:pk>/permissions/", "put"): RE,
    ("api/v1/role-assignments/", "get"): RV,
    ("api/v1/role-assignments/", "post"): RA,
    ("api/v1/role-assignments/<uuid:pk>/", "get"): RV,
    ("api/v1/role-assignments/<uuid:pk>/", "patch"): RA,
    ("api/v1/role-assignments/<uuid:pk>/", "delete"): RA,
    ("api/v1/reports/", "get"): RPV,
    ("api/v1/reports/<str:code>/data/", "post"): RPV,
    ("api/v1/reports/<str:code>/export/", "post"): RPX,
    ("api/v1/reports/<str:code>/access/", "get"): RPM,
    ("api/v1/reports/<str:code>/access/", "patch"): RPM,
    ("api/v1/report-executions/", "get"): RPV,
    ("api/v1/snapshots/", "get"): SNV,
    ("api/v1/snapshots/<uuid:pk>/lines/", "get"): SNV,
    ("api/v1/snapshots/<uuid:pk>/statement/", "get"): SNV,
    ("api/v1/search/", "get"): SEARCH,
    ("api/v1/report-executions/<uuid:pk>/", "get"): RPV,
    ("api/v1/report-executions/<uuid:pk>/download-url/", "post"): RPX,
    ("api/v1/saved-reports/", "get"): RPV,
    ("api/v1/saved-reports/", "post"): RPV,
    ("api/v1/saved-reports/<uuid:pk>/", "delete"): RPV,
}  # fmt: skip

EVERY = "every permission"
# username -> (organization, permissions held there). The warehouse lists of the scopes are in test_warehouse_scope.
HELD: dict[str, tuple[str, set[str] | str]] = {
    "orgadmin": ("SPECTRUM-DEMO", EVERY),
    "demo2admin": ("DEMO-2", EVERY),
    "nazrul": (
        "SPECTRUM-DEMO",
        {
            SNV,
            DBV,
            RPV,
            RPX,
            UV,
            EV,
            MV,
            WV,
            LM,
            WP,
            STV,
            STI,
            STO,
            RTN,
            STC,
            PMV,
            ADJ,
            FV,
            FU,
            IDM,
            LBL,
            REV,
            TRC,
            TRD,
            TRR,
            TRA,
            RSV,
            RAK,
            RQV,
            RQI,
            CM,
            RQA,
        }
        | {MSI, MSO},
    ),
    "abul": (
        "SPECTRUM-DEMO",
        {RQV, RQI, DBV, EV, MV, WV, STV, STI, STO, RTN, STC, PMV, FV, FU, IDM, LBL, TRC, TRD, TRR, MSI, MSO},
    ),
    "moinal": (
        "SPECTRUM-DEMO",
        {RQV, RQI, DBV, EV, MV, WV, STV, STI, STO, RTN, STC, PMV, FV, FU, IDM, LBL, TRC, TRD, TRR, MSI, MSO},
    ),
    "hossain": (
        "SPECTRUM-DEMO",
        {RQV, RQI, DBV, EV, MV, WV, STV, STI, STO, RTN, STC, PMV, FV, FU, IDM, LBL, TRC, TRD, TRR, MSI, MSO},
    ),
    "kamrul": (
        "SPECTRUM-DEMO",
        {RQV, RQI, DBV, EV, MV, WV, STV, STI, STO, RTN, STC, PMV, FV, FU, IDM, LBL, TRC, TRD, TRR, MSI, MSO},
    ),
    "sumi": ("SPECTRUM-DEMO", {RQV, RQA, DBV, RPV, RPX, EV, MV, WV, STV}),
    "rahima": ("SPECTRUM-DEMO", {RQV, RQC, DBV, MV, FV, FU}),
    "mgmt": ("SPECTRUM-DEMO", {SNV, DBV, RPV, RPX, DBM, WV, VV, STV}),
    "guard": ("SPECTRUM-DEMO", set()),
}


def _routes(patterns, prefix=""):
    for pattern in patterns:
        route = prefix + str(pattern.pattern)
        if isinstance(pattern, URLResolver):
            yield from _routes(pattern.url_patterns, route)
        elif isinstance(pattern, URLPattern):
            yield route, pattern.callback


def api_routes() -> dict[str, object]:
    return {r: cb for r, cb in _routes(get_resolver().url_patterns) if r.startswith("api/v1/")}


def concrete(route: str) -> str:
    return "/" + re.sub(r"<[^>]+>", str(uuid.uuid4()), route)


def test_every_route_is_in_the_table():
    in_table = {route for route, _ in REQUIRES}
    assert in_table == set(api_routes()), "add the new route (and its methods) to REQUIRES"
    for route, callback in api_routes().items():
        view_class = callback.cls  # type: ignore[attr-defined]
        actions = getattr(callback, "actions", None)
        served = set(actions) if actions else {m for m in view_class.http_method_names if hasattr(view_class, m)}
        served -= {"head", "options"}
        listed = {m for r, m in REQUIRES if r == route}
        assert listed == served, f"{route}: the table lists {sorted(listed)}, the view serves {sorted(served)}"


@pytest.fixture
def seeded(monkeypatch):
    from core.accounts.adapters.keycloak_admin import MockKeycloakAdmin

    monkeypatch.setenv("SEED_DEMO_PASSWORD", "Test-only-9x!")
    MockKeycloakAdmin.clear()
    call_command("seed_demo", stdout=StringIO())


def test_every_demo_role_gets_exactly_what_it_holds(seeded):
    problems: list[str] = []
    for username, (org_code, held) in HELD.items():
        org = Organization.objects.get(code=org_code)
        client = client_for(User.objects.get(username=username), org)
        allowed = set(registry.codes()) if held == EVERY else held
        for (route, method), needs in REQUIRES.items():
            res = getattr(client, method)(concrete(route), {}, format="json")
            if needs in (AUTH, MEMBER):
                ok = True
            elif needs == SUPER:
                ok = False
            elif isinstance(needs, tuple):  # any one of them
                ok = any(code in allowed for code in needs)
            else:
                ok = needs in allowed
            if (ok and res.status_code in (401, 403)) or res.status_code >= 500:
                problems.append(
                    f"{username} {method.upper()} /{route} -> {res.status_code}, expected it to pass the gate"
                )
            elif not ok and (res.status_code != 403 or res.json()["error"]["code"] != "permission_denied"):
                problems.append(
                    f"{username} {method.upper()} /{route} -> {res.status_code}, expected 403 permission_denied"
                )
    assert not problems, "\n".join(problems)


def test_super_admin_passes_every_gate(seeded):
    spectrum = Organization.objects.get(code="SPECTRUM-DEMO")
    client = client_for(User.objects.get(username="superadmin"), spectrum)
    for (route, method), _needs in REQUIRES.items():
        res = getattr(client, method)(concrete(route), {}, format="json")
        assert (
            res.status_code not in (401, 403) and res.status_code < 500
        ), f"{method.upper()} /{route} -> {res.status_code}"


def test_naming_an_organization_you_do_not_belong_to_is_403_everywhere(seeded):
    other = Organization.objects.get(code="DEMO-2")
    client = client_for(User.objects.get(username="mgmt"), other)
    for (route, method), needs in REQUIRES.items():
        if needs in (AUTH, SUPER) and not route.endswith(("tree/", "fiscal-years/")):
            continue  # not organization-scoped endpoints
        if route.startswith(("api/v1/me/", "api/v1/organizations/")):
            continue
        res = getattr(client, method)(concrete(route), {}, format="json")
        assert res.status_code == 403 and res.json()["error"]["code"] == "organization_forbidden", f"{method} {route}"


def test_me_permissions_match_effective_scope_for_every_demo_user(seeded):
    from core.rbac import selectors

    for username, (org_code, _held) in HELD.items():
        user, org = User.objects.get(username=username), Organization.objects.get(code=org_code)
        body = client_for(user, org).get("/api/v1/me/").json()
        listed = {p["code"]: p for p in body["permissions"]}
        for code in registry.codes():
            scope = selectors.effective_scope(user, org, code)
            assert (code in listed) == scope.granted, f"{username} {code}"
            if scope.granted:
                assert listed[code]["everything"] == scope.everything
                assert set(listed[code]["org_unit_ids"]) == {str(i) for i in scope.org_unit_ids}
                assert set(listed[code]["warehouse_ids"]) == {str(i) for i in scope.warehouse_ids}


def test_a_store_in_charge_sees_the_users_of_their_unit_and_nobody_else(seeded):
    spectrum = Organization.objects.get(code="SPECTRUM-DEMO")
    names = {
        r["username"]
        for r in client_for(User.objects.get(username="nazrul"), spectrum).get("/api/v1/users/").json()["results"]
    }
    assert {"nazrul", "abul", "sumi"} <= names and "superadmin" not in names  # Head Office + Accounts + ICT
    assert "guard" not in names  # Chattogram Region is not under Head Office


def test_aliases_in_the_table_do_not_shadow_each_other():
    """A later `SV, SM = ...` once silently replaced the settings codes, so the settings routes were checked against
    supplier permissions. The table's expectations are spelled out here for the routes that share short names."""
    assert REQUIRES[("api/v1/settings/", "get")] == "settings.config.view"
    assert REQUIRES[("api/v1/settings/<str:key>/", "put")] == "settings.config.manage"
    assert REQUIRES[("api/v1/number-series/", "post")] == "settings.config.manage"
    assert REQUIRES[("api/v1/suppliers/", "get")] == "masterdata.supplier.view"
    assert REQUIRES[("api/v1/suppliers/", "post")] == "masterdata.supplier.manage"
