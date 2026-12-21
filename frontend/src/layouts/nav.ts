import { APPROVE_PERMISSIONS } from '@/api/approvals';
import type { IconName } from './icons';

export interface NavItem {
  id: string;
  path: string;
  icon: IconName;
  /** Key in the `menu` namespace under `item.` */
  labelKey: string;
  /** Shown only to users who hold one of these permissions (convenience: the API checks again). */
  anyOf?: string[];
  /** Shown only where there is more than one active pool or grade (CR-101). */
  dimensions?: boolean;
}
export interface NavGroup {
  /** Key in the `menu` namespace under `group.`; null = ungrouped (top). */
  groupKey: string | null;
  items: NavItem[];
}

// Same structure as the mockup. Items with `anyOf` are filtered by the user's permissions from /me/.
export const NAV: NavGroup[] = [
  {
    groupKey: null,
    items: [{ id: 'dashboard', path: '/', icon: 'dashboard', labelKey: 'dashboard' }],
  },
  {
    groupKey: 'inventory',
    items: [
      {
        id: 'stock',
        path: '/stock',
        icon: 'stock',
        labelKey: 'stockEnquiry',
        anyOf: ['inventory.stock.view'],
      },
      {
        id: 'opening',
        path: '/opening-stock',
        icon: 'stock',
        labelKey: 'openingStock',
        anyOf: ['inventory.opening.post'],
      },
      {
        id: 'receive',
        path: '/stock-in',
        icon: 'stock',
        labelKey: 'stockIn',
        anyOf: ['inventory.stock_in.post'],
      },
      {
        id: 'issue',
        path: '/stock-out',
        icon: 'issue',
        labelKey: 'stockOut',
        anyOf: ['inventory.stock_out.post'],
      },
      {
        id: 'returns',
        path: '/returns',
        icon: 'stock',
        labelKey: 'returns',
        anyOf: ['inventory.return.post'],
      },
      {
        id: 'adjustments',
        path: '/adjustments',
        icon: 'stock',
        labelKey: 'adjustments',
        anyOf: ['inventory.adjustment.post'],
      },
      {
        id: 'status-changes',
        path: '/status-changes',
        icon: 'stock',
        labelKey: 'statusChanges',
        anyOf: ['inventory.status.change'],
      },
      {
        id: 'pool-moves',
        path: '/pool-moves',
        icon: 'stock',
        labelKey: 'poolMoves',
        anyOf: ['inventory.pool.move'],
        dimensions: true,
      },
      {
        id: 'transfers',
        path: '/transfers',
        icon: 'stock',
        labelKey: 'transfers',
        anyOf: ['inventory.stock.view'],
      },
      {
        id: 'reorder',
        path: '/reorder-events',
        icon: 'stock',
        labelKey: 'reorder',
        anyOf: ['inventory.stock.view'],
      },
      {
        id: 'labels',
        path: '/labels',
        icon: 'scan',
        labelKey: 'labels',
        anyOf: ['identification.label.print'],
      },
      {
        id: 'mass-in',
        path: '/scan/in',
        icon: 'scan',
        labelKey: 'massIn',
        anyOf: ['inventory.mass_stock_in.post'],
      },
      {
        id: 'scan',
        path: '/scan/out',
        icon: 'scan',
        labelKey: 'massOut',
        anyOf: ['inventory.mass_stock_out.post'],
      },
    ],
  },
  {
    groupKey: 'workflow',
    items: [
      {
        id: 'approvals',
        path: '/approvals',
        icon: 'requisition',
        labelKey: 'approvals',
        anyOf: APPROVE_PERMISSIONS,
      },
      {
        id: 'requisition',
        path: '/requisitions',
        icon: 'requisition',
        labelKey: 'requisitions',
        anyOf: ['workflow.requisition.view'],
      },
      {
        id: 'storeQueue',
        path: '/requisitions/queue',
        icon: 'issue',
        labelKey: 'storeQueue',
        anyOf: ['workflow.requisition.issue'],
      },
      {
        id: 'custody',
        path: '/custody',
        icon: 'item',
        labelKey: 'custody',
        anyOf: ['workflow.custody.manage'],
      },
      { id: 'myCustody', path: '/custody/mine', icon: 'item', labelKey: 'myCustody' },
    ],
  },
  {
    groupKey: 'masterData',
    items: [
      {
        id: 'item',
        path: '/items',
        icon: 'item',
        labelKey: 'items',
        anyOf: ['masterdata.item.view'],
      },
      {
        id: 'categories',
        path: '/categories',
        icon: 'item',
        labelKey: 'categories',
        anyOf: ['masterdata.item.view'],
      },
      {
        id: 'item-types',
        path: '/item-types',
        icon: 'item',
        labelKey: 'itemTypes',
        anyOf: ['masterdata.item.view'],
      },
      {
        id: 'units',
        path: '/units',
        icon: 'item',
        labelKey: 'units',
        anyOf: ['masterdata.item.view'],
      },
      {
        id: 'stock-pools',
        path: '/stock-pools',
        icon: 'item',
        labelKey: 'stockPools',
        anyOf: ['inventory.pool.manage'],
      },
      {
        id: 'stock-grades',
        path: '/stock-grades',
        icon: 'item',
        labelKey: 'stockGrades',
        anyOf: ['inventory.pool.manage'],
      },
      {
        id: 'brands',
        path: '/brands',
        icon: 'item',
        labelKey: 'brands',
        anyOf: ['masterdata.item.view'],
      },
      {
        id: 'manufacturers',
        path: '/manufacturers',
        icon: 'item',
        labelKey: 'manufacturers',
        anyOf: ['masterdata.item.view'],
      },
      {
        id: 'suppliers',
        path: '/suppliers',
        icon: 'users',
        labelKey: 'suppliers',
        anyOf: ['masterdata.supplier.view'],
      },
      {
        id: 'parties',
        path: '/parties',
        icon: 'users',
        labelKey: 'parties',
        anyOf: ['masterdata.item.view'],
      },
      {
        id: 'warehouse',
        path: '/warehouses',
        icon: 'warehouse',
        labelKey: 'warehouses',
        anyOf: ['warehouses.warehouse.view'],
      },
    ],
  },
  {
    groupKey: 'reports',
    items: [
      {
        id: 'reports',
        path: '/reports',
        icon: 'reports',
        labelKey: 'reports',
        anyOf: ['analytics.report.view', 'analytics.snapshot.view'],
      },
    ],
  },
  {
    groupKey: 'admin',
    items: [
      {
        id: 'users',
        path: '/admin/users',
        icon: 'users',
        labelKey: 'users',
        anyOf: ['users.user.view'],
      },
      {
        id: 'employees',
        path: '/admin/employees',
        icon: 'users',
        labelKey: 'employees',
        anyOf: ['users.employee.view'],
      },
      {
        id: 'roles',
        path: '/admin/roles',
        icon: 'roles',
        labelKey: 'roles',
        anyOf: ['rbac.role.view'],
      },
      { id: 'org-units', path: '/admin/org-units', icon: 'warehouse', labelKey: 'orgUnits' },
      {
        id: 'organization',
        path: '/admin/organization',
        icon: 'settings',
        labelKey: 'organization',
      },
      {
        id: 'audit',
        path: '/admin/audit',
        icon: 'reports',
        labelKey: 'auditLog',
        anyOf: ['audit.log.view'],
      },
      {
        id: 'logins',
        path: '/admin/logins',
        icon: 'requisition',
        labelKey: 'loginHistory',
        anyOf: ['audit.login.view'],
      },
      {
        id: 'sessions',
        path: '/admin/sessions',
        icon: 'users',
        labelKey: 'sessions',
        anyOf: ['users.session.force_logout'],
      },
      {
        id: 'notification-rules',
        path: '/admin/notifications/rules',
        icon: 'bell',
        labelKey: 'notificationRules',
        anyOf: ['notifications.rule.manage'],
      },
      {
        id: 'approval-chains',
        path: '/admin/approval-workflows',
        icon: 'settings',
        labelKey: 'approvalChains',
        anyOf: ['workflow.approval.manage'],
      },
      {
        id: 'entitlements',
        path: '/admin/entitlements',
        icon: 'settings',
        labelKey: 'entitlements',
        anyOf: ['workflow.entitlement.manage'],
      },
      {
        id: 'identification',
        path: '/admin/identification',
        icon: 'scan',
        labelKey: 'identificationPolicies',
        anyOf: ['identification.policy.manage'],
      },
      {
        id: 'custom-fields',
        path: '/admin/custom-fields',
        icon: 'settings',
        labelKey: 'customFields',
        anyOf: ['masterdata.customfield.manage'],
      },
      {
        id: 'setup',
        path: '/admin/setup',
        icon: 'requisition',
        labelKey: 'setupChecklist',
        anyOf: ['masterdata.item.view'],
      },
      {
        id: 'imports',
        path: '/admin/imports',
        icon: 'requisition',
        labelKey: 'imports',
        anyOf: ['imports.job.run'],
      },
      {
        id: 'settings',
        path: '/admin/settings',
        icon: 'settings',
        labelKey: 'masterSettings',
        anyOf: ['settings.config.view'],
      },
    ],
  },
];

export const NAV_ITEMS: NavItem[] = NAV.flatMap((g) => g.items);
