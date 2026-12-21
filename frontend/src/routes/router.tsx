import { createBrowserRouter } from 'react-router';
import { APPROVE_PERMISSIONS } from '@/api/approvals';
import { RequireAuth } from '@/auth/RequireAuth';
import { AppShell } from '@/layouts/AppShell';
import { ErrorPage } from './ErrorPage';
import { RequirePermission } from './RequirePermission';

const placeholder = () => import('./PlaceholderPage');
// Feature folders contribute their lazy routes below; the rest are placeholders until their phase.
const DOCUMENT_PATHS = [
  'stock-in',
  'stock-out',
  'returns',
  'adjustments',
  'status-changes',
  'pool-moves',
];
const documentsPage = () => import('@/features/inventory/documents/DocumentsPage');
const documentPage = () => import('@/features/inventory/documents/DocumentPage');
const PLACEHOLDER_PATHS: string[] = [];

export const routes = [
  { path: '/signin-callback', lazy: () => import('./SignInCallback'), errorElement: <ErrorPage /> },
  {
    path: '/',
    element: (
      <RequireAuth>
        <AppShell />
      </RequireAuth>
    ),
    errorElement: <ErrorPage />,
    children: [
      { index: true, lazy: () => import('@/features/analytics/DashboardPage') },
      {
        path: 'admin/organization',
        lazy: () => import('@/features/organizations/OrganizationPage'),
      },
      { path: 'admin/org-units', lazy: () => import('@/features/organizations/OrgUnitsPage') },
      {
        element: <RequirePermission anyOf={['users.user.view']} />,
        children: [
          { path: 'admin/users', lazy: () => import('@/features/accounts/UsersPage') },
          { path: 'admin/users/:id', lazy: () => import('@/features/accounts/UserDetailPage') },
        ],
      },
      {
        element: <RequirePermission anyOf={['users.employee.view']} />,
        children: [
          { path: 'admin/employees', lazy: () => import('@/features/accounts/EmployeesPage') },
        ],
      },
      {
        element: <RequirePermission anyOf={['rbac.role.view']} />,
        children: [{ path: 'admin/roles', lazy: () => import('@/features/rbac/RolesPage') }],
      },
      {
        element: <RequirePermission anyOf={['audit.log.view']} />,
        children: [{ path: 'admin/audit', lazy: () => import('@/features/audit/AuditLogPage') }],
      },
      {
        element: <RequirePermission anyOf={['audit.login.view']} />,
        children: [
          { path: 'admin/logins', lazy: () => import('@/features/audit/LoginHistoryPage') },
        ],
      },
      {
        element: <RequirePermission anyOf={['users.session.force_logout']} />,
        children: [{ path: 'admin/sessions', lazy: () => import('@/features/audit/SessionsPage') }],
      },
      {
        lazy: () => import('@/features/settings_registry/SettingsLayout'),
        children: [
          {
            element: <RequirePermission anyOf={['settings.config.view']} />,
            children: [
              {
                path: 'admin/settings',
                lazy: () => import('@/features/settings_registry/MasterSettingsPage'),
              },
              {
                path: 'admin/settings/modules',
                lazy: () => import('@/features/settings_registry/ModulesPage'),
              },
              {
                path: 'admin/settings/numbering',
                lazy: () => import('@/features/settings_registry/NumberSeriesPage'),
              },
              {
                path: 'admin/settings/terminology',
                lazy: () => import('@/features/settings_registry/TerminologyPage'),
              },
            ],
          },
          {
            element: <RequirePermission anyOf={['settings.email.manage']} />,
            children: [
              {
                path: 'admin/settings/email',
                lazy: () => import('@/features/notifications/EmailSettingsPage'),
              },
            ],
          },
          {
            element: <RequirePermission anyOf={['notifications.rule.manage']} />,
            children: [
              {
                path: 'admin/notifications/rules',
                lazy: () => import('@/features/notifications/RulesPage'),
              },
            ],
          },
        ],
      },
      {
        element: <RequirePermission anyOf={['masterdata.item.view']} />,
        children: [
          { path: 'items', lazy: () => import('@/features/masterdata/ItemsPage') },
          { path: 'items/:id', lazy: () => import('@/features/masterdata/ItemDetailPage') },
          { path: 'units', lazy: () => import('@/features/masterdata/UnitsPage') },
          { path: 'categories', lazy: () => import('@/features/masterdata/CategoriesPage') },
          { path: 'item-types', lazy: () => import('@/features/masterdata/ItemTypesPage') },
          { path: 'brands', lazy: () => import('@/features/masterdata/BrandsPage') },
          {
            path: 'stock-pools',
            lazy: () => import('@/features/masterdata/StockDimensionPages'),
          },
          {
            path: 'stock-grades',
            lazy: async () => ({
              Component: (await import('@/features/masterdata/StockDimensionPages')).GradesPage,
            }),
          },
          {
            path: 'manufacturers',
            lazy: () => import('@/features/masterdata/ManufacturersPage'),
          },
          { path: 'parties', lazy: () => import('@/features/masterdata/PartiesPage') },
          {
            path: 'admin/setup',
            lazy: () => import('@/features/masterdata/SetupChecklistPage'),
          },
        ],
      },
      {
        element: <RequirePermission anyOf={['warehouses.warehouse.view']} />,
        children: [
          { path: 'warehouses', lazy: () => import('@/features/warehouses/WarehousesPage') },
          { path: 'warehouses/levels', lazy: () => import('@/features/warehouses/LevelsPage') },
          {
            path: 'warehouses/:id',
            lazy: () => import('@/features/warehouses/WarehouseDetailPage'),
          },
        ],
      },
      {
        element: <RequirePermission anyOf={['identification.label.print']} />,
        children: [{ path: 'labels', lazy: () => import('@/features/identification/LabelsPage') }],
      },
      {
        element: <RequirePermission anyOf={['inventory.mass_stock_in.post']} />,
        children: ['scan/in', 'scan/in/:id'].map((path) => ({
          path,
          lazy: () => import('@/features/identification/MassInPage'),
        })),
      },
      {
        element: <RequirePermission anyOf={['inventory.mass_stock_out.post']} />,
        children: ['scan/out', 'scan/out/:id'].map((path) => ({
          path,
          lazy: () => import('@/features/identification/MassOutPage'),
        })),
      },
      {
        element: <RequirePermission anyOf={['workflow.requisition.view']} />,
        children: ['requisitions', 'requisitions/new', 'requisitions/:id'].map((path) => ({
          path,
          lazy:
            path === 'requisitions'
              ? () => import('@/features/workflow/requisitions/RequisitionsPage')
              : () => import('@/features/workflow/requisitions/RequisitionPage'),
        })),
      },
      {
        element: <RequirePermission anyOf={['workflow.requisition.issue']} />,
        children: [
          {
            path: 'requisitions/queue',
            lazy: () => import('@/features/workflow/requisitions/QueuePage'),
          },
          {
            path: 'requisitions/:id/issue',
            lazy: () => import('@/features/workflow/requisitions/IssuePage'),
          },
        ],
      },
      {
        element: <RequirePermission anyOf={['workflow.custody.manage']} />,
        children: [
          { path: 'custody', lazy: () => import('@/features/workflow/custody/CustodyPage') },
        ],
      },
      { path: 'custody/mine', lazy: () => import('@/features/workflow/custody/MyCustodyPage') },
      {
        element: <RequirePermission anyOf={APPROVE_PERMISSIONS} />,
        children: [{ path: 'approvals', lazy: () => import('@/features/workflow/InboxPage') }],
      },
      {
        element: <RequirePermission anyOf={['workflow.approval.manage']} />,
        children: [
          {
            path: 'admin/approval-workflows',
            lazy: () => import('@/features/workflow/ChainsPage'),
          },
        ],
      },
      {
        element: <RequirePermission anyOf={['workflow.entitlement.manage']} />,
        children: [
          {
            path: 'admin/entitlements',
            lazy: () => import('@/features/workflow/entitlements/EntitlementsPage'),
          },
        ],
      },
      {
        element: <RequirePermission anyOf={['identification.policy.manage']} />,
        children: [
          {
            path: 'admin/identification',
            lazy: () => import('@/features/identification/PoliciesPage'),
          },
        ],
      },
      {
        element: <RequirePermission anyOf={['inventory.stock.view']} />,
        children: [
          { path: 'stock', lazy: () => import('@/features/inventory/StockPage') },
          { path: 'stock/ledger', lazy: () => import('@/features/inventory/LedgerPage') },
          { path: 'stock/lots', lazy: () => import('@/features/inventory/LotsPage') },
          { path: 'stock/units/:id', lazy: () => import('@/features/inventory/UnitPage') },
          {
            path: 'stock/transactions/:id',
            lazy: () => import('@/features/inventory/TransactionPage'),
          },
          { path: 'reorder-events', lazy: () => import('@/features/inventory/ReorderPage') },
          { path: 'transfers', lazy: () => import('@/features/inventory/transfers/TransfersPage') },
          {
            path: 'transfers/in-transit',
            lazy: () => import('@/features/inventory/transfers/InTransitPage'),
          },
          {
            path: 'transfers/new',
            lazy: () => import('@/features/inventory/transfers/TransferPage'),
          },
          {
            path: 'transfers/:id',
            lazy: () => import('@/features/inventory/transfers/TransferPage'),
          },
          ...DOCUMENT_PATHS.flatMap((path) => [
            { path, lazy: documentsPage },
            { path: `${path}/new`, lazy: documentPage },
            { path: `${path}/:id`, lazy: documentPage },
          ]),
        ],
      },
      {
        element: <RequirePermission anyOf={['analytics.report.view', 'analytics.snapshot.view']} />,
        children: [
          {
            path: 'reports/snapshots',
            lazy: () => import('@/features/analytics/reports/SnapshotsPage'),
          },
          { path: 'reports', lazy: () => import('@/features/analytics/reports/ReportsPage') },
          { path: 'reports/saved', lazy: () => import('@/features/analytics/reports/SavedPage') },
          {
            path: 'reports/history',
            lazy: () => import('@/features/analytics/reports/HistoryPage'),
          },
          {
            path: 'reports/run/:code',
            lazy: () => import('@/features/analytics/reports/RunnerPage'),
          },
        ],
      },
      {
        element: <RequirePermission anyOf={['inventory.opening.post']} />,
        children: [
          {
            path: 'opening-stock',
            lazy: () => import('@/features/inventory/OpeningStockPage'),
          },
        ],
      },
      {
        element: <RequirePermission anyOf={['imports.job.run']} />,
        children: [{ path: 'admin/imports', lazy: () => import('@/features/imports/ImportsPage') }],
      },
      {
        element: <RequirePermission anyOf={['masterdata.item.create', 'masterdata.item.edit']} />,
        children: [
          { path: 'items/new', lazy: () => import('@/features/masterdata/ItemFormPage') },
          { path: 'items/:id/edit', lazy: () => import('@/features/masterdata/ItemFormPage') },
        ],
      },
      {
        element: <RequirePermission anyOf={['masterdata.supplier.view']} />,
        children: [
          { path: 'suppliers', lazy: () => import('@/features/masterdata/SuppliersPage') },
        ],
      },
      {
        element: <RequirePermission anyOf={['masterdata.customfield.manage']} />,
        children: [
          {
            path: 'admin/custom-fields',
            lazy: () => import('@/features/masterdata/CustomFieldsPage'),
          },
        ],
      },
      { path: 'notifications', lazy: () => import('@/features/notifications/NotificationsPage') },
      { path: 'me/sessions', lazy: () => import('@/features/audit/MySessionsPage') },
      { path: 'me/logins', lazy: () => import('@/features/audit/MyLoginsPage') },
      { path: 'profile', lazy: () => import('@/features/accounts/ProfilePage') },
      { path: 'preferences', lazy: () => import('@/features/accounts/PreferencesPage') },
      ...PLACEHOLDER_PATHS.map((path) => ({ path, lazy: placeholder })),
      { path: '*', lazy: () => import('./NotFoundPage') },
    ],
  },
];

export const createRouter = () => createBrowserRouter(routes);
