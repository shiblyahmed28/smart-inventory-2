import { Progress, Tag } from 'antd';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { useStockQuery } from '@/api/inventory';
import { useRowCount } from '@/api/masterdata';
import { useMe } from '@/api/me';
import { useEmailConfig } from '@/api/notifications';
import { useOrganization } from '@/api/organizations';
import { useCan } from '@/auth/useCan';
import { PageHead } from '@/components/PageHead';
import { LoadingState } from '@/components/states';

type Check = {
  id: string;
  /** Where to go to do it. */
  to: string;
  /** Needs this permission to open the screen; the step is shown either way. */
  perm?: string;
  /** done / not done, or undefined while it loads or when it cannot be known yet. */
  done: boolean | undefined;
  /** Shown beside the title (a count). */
  detail?: string;
  /** The person may not read this list, so it cannot be counted for them. */
  restricted?: boolean;
};

/** The first-day checklist for a new organization: what to set up, in a sensible order, with a live "done" mark from the
 * data itself. */
export default function SetupChecklistPage() {
  const { t } = useTranslation('masterdata');
  const can = useCan();
  const me = useMe();
  const orgId =
    me.data?.permissions_organization ??
    me.data?.organizations.find((o) => o.is_default)?.id ??
    null;
  const organization = useOrganization(orgId);
  const email = useEmailConfig();
  const fiscal = useRowCount('/api/v1/fiscal-years/');
  const uoms = useRowCount('/api/v1/uoms/');
  const categories = useRowCount('/api/v1/categories/');
  const types = useRowCount('/api/v1/item-types/');
  const items = useRowCount('/api/v1/items/');
  const roles = useRowCount('/api/v1/roles/');
  const assignments = useRowCount('/api/v1/role-assignments/');
  const canSeeWarehouses = can('warehouses.warehouse.view');
  const warehouses = useRowCount('/api/v1/warehouses/', canSeeWarehouses);
  const locations = useRowCount('/api/v1/locations/', canSeeWarehouses);

  const canSeeStock = can('inventory.stock.view');
  const openings = useStockQuery<{ results: unknown[] }>(
    'transactions',
    '/api/v1/transactions/',
    { txn_type: 'OPENING', state: 'POSTED', page_size: 1 },
    canSeeStock,
  );

  const known = (q: { data?: number }): boolean | undefined =>
    q.data === undefined ? undefined : q.data > 0;
  const count = (q: { data?: number }) => (q.data === undefined ? undefined : String(q.data));

  const checks: Check[] = [
    {
      id: 'organization',
      to: '/admin/organization',
      done: organization.data ? Boolean(organization.data.legal_name) : undefined,
    },
    { id: 'fiscalYear', to: '/admin/organization', done: known(fiscal), detail: count(fiscal) },
    {
      id: 'email',
      to: '/admin/settings/email',
      perm: 'settings.config.view',
      done: email.data ? email.data.configured : undefined,
    },
    {
      id: 'uoms',
      to: '/units',
      perm: 'masterdata.item.view',
      done: known(uoms),
      detail: count(uoms),
    },
    {
      id: 'categories',
      to: '/categories',
      perm: 'masterdata.item.view',
      done: known(categories),
      detail: count(categories),
    },
    {
      id: 'itemTypes',
      to: '/item-types',
      perm: 'masterdata.item.view',
      done: known(types),
      detail: count(types),
    },
    {
      id: 'items',
      to: '/items',
      perm: 'masterdata.item.view',
      done: known(items),
      detail: count(items),
    },
    {
      id: 'warehouses',
      to: '/warehouses',
      perm: 'warehouses.warehouse.view',
      done: canSeeWarehouses ? known(warehouses) : undefined,
      detail: count(warehouses),
      restricted: !canSeeWarehouses,
    },
    {
      id: 'locations',
      to: '/warehouses',
      perm: 'warehouses.warehouse.view',
      done: canSeeWarehouses ? known(locations) : undefined,
      detail: count(locations),
      restricted: !canSeeWarehouses,
    },
    {
      id: 'roles',
      to: '/admin/roles',
      perm: 'rbac.role.view',
      // roles exist and someone holds one
      done:
        known(roles) === undefined || known(assignments) === undefined
          ? undefined
          : known(roles) && known(assignments),
      detail: count(roles),
    },
    {
      id: 'openingStock',
      to: '/opening-stock',
      perm: 'inventory.opening.post',
      // an opening that was posted and not reversed
      done: openings.data ? openings.data.results.length > 0 : undefined,
      restricted: !canSeeStock,
    },
  ];
  const countable = checks.filter((c) => !c.restricted);
  const finished = countable.filter((c) => c.done).length;
  const loading = countable.some((c) => c.done === undefined);

  return (
    <>
      <PageHead title={t('setup.title')} note={t('setup.note')} />
      <div className="card">
        {loading ? (
          <LoadingState />
        ) : (
          <Progress
            percent={Math.round((finished / countable.length) * 100)}
            format={() => t('setup.progress', { done: finished, total: countable.length })}
          />
        )}
        <ol className="setup-list">
          {checks.map((c) => {
            const allowed = c.perm === undefined || can(c.perm);
            return (
              <li key={c.id} data-testid={`setup-${c.id}`}>
                <div className="setup-main">
                  {c.restricted ? (
                    <Tag>{t('setup.restricted')}</Tag>
                  ) : c.done === undefined ? (
                    <Tag>{t('setup.checking')}</Tag>
                  ) : c.done ? (
                    <Tag color="success">{t('setup.done')}</Tag>
                  ) : (
                    <Tag color="warning">{t('setup.todo')}</Tag>
                  )}
                  <strong>{t(`setup.steps.${c.id}.title`)}</strong>
                  {c.detail && <span className="muted"> · {c.detail}</span>}
                </div>
                <div className="muted">{t(`setup.steps.${c.id}.text`)}</div>
                {allowed && <Link to={c.to}>{t('setup.open')}</Link>}
              </li>
            );
          })}
        </ol>
      </div>
    </>
  );
}
export { SetupChecklistPage as Component };
