import { App as AntApp, Button, Switch } from 'antd';
import type { TableColumnsType } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useEntitlementActions } from '@/api/entitlements';
import type { EntitlementRule } from '@/api/entitlements';
import { errorText } from '@/api/errors';
import { newIdempotencyKey } from '@/api/idempotency';
import { usePagedList } from '@/api/paged';
import { DataTable } from '@/components/DataTable';
import { PageHead } from '@/components/PageHead';
import { useListState } from '@/components/useListState';
import { formatQty } from '@/i18n/decimal';
import { useChoices } from '../common';
import { EntitlementModal } from './EntitlementModal';

/** How much of what a person may ask for in a period, and what happens above it. */
export default function EntitlementsPage() {
  const { t, i18n } = useTranslation('workflow');
  const { message } = AntApp.useApp();
  const lang = i18n.language;
  const list = useListState({});
  const rules = usePagedList<EntitlementRule>('entitlements', '/api/v1/entitlements/', list.params);
  const { setActive } = useEntitlementActions();
  const choices = useChoices(lang);
  const [dialog, setDialog] = useState<{ rule: EntitlementRule | null }>();

  const who = (r: EntitlementRule) => {
    if (r.who_type === 'ROLE')
      return choices.roles.find((x) => x.value === r.role)?.label ?? r.role_name;
    if (r.who_type === 'DESIGNATION') return r.designation;
    return r.who_type === 'ORG_UNIT' ? r.org_unit_name : r.employee_name;
  };
  const what = (r: EntitlementRule) =>
    r.item ? `${r.item_code} · ${r.item_name}` : (r.category_name ?? '');

  const columns: TableColumnsType<EntitlementRule> = [
    {
      title: t('rules.who'),
      key: 'who_type',
      sorter: true,
      render: (_, r) => `${t(`rules.whoType.${r.who_type}`)}: ${who(r) ?? ''}`,
    },
    { title: t('rules.what'), key: 'what', render: (_, r) => what(r) },
    { title: t('rules.qty'), key: 'qty', sorter: true, render: (_, r) => formatQty(r.qty, lang) },
    {
      title: t('rules.period'),
      key: 'period',
      sorter: true,
      render: (_, r) => t(`rules.periods.${r.period}`),
    },
    { title: t('rules.mode'), key: 'mode', render: (_, r) => t(`rules.modes.${r.mode}`) },
    {
      title: t('chains.on'),
      key: 'is_active',
      render: (_, r) => (
        <Switch
          size="small"
          aria-label={t('rules.switch', { name: `${who(r) ?? ''} — ${what(r)}` })}
          checked={r.is_active}
          onChange={(active) =>
            setActive.mutate(
              { id: r.id, active, key: newIdempotencyKey() },
              { onError: (error) => void message.error(errorText(error)) },
            )
          }
        />
      ),
    },
    {
      title: '',
      key: 'actions',
      render: (_, r) => (
        <Button size="small" onClick={() => setDialog({ rule: r })}>
          {t('edit', { ns: 'common' })}
        </Button>
      ),
    },
  ];

  return (
    <>
      <PageHead
        title={t('rules.title')}
        note={t('rules.note')}
        actions={
          <Button type="primary" onClick={() => setDialog({ rule: null })}>
            {t('rules.add')}
          </Button>
        }
      />
      <div className="card">
        <DataTable<EntitlementRule>
          caption={t('rules.title')}
          rowKey={(r) => r.id}
          columns={columns}
          rows={rules.data?.results}
          total={rules.data?.count ?? 0}
          state={list.table}
          onChange={list.setTable}
          loading={rules.isLoading || rules.isFetching}
          error={rules.error}
          onRetry={() => void rules.refetch()}
          emptyTitle={t('rules.emptyTitle')}
          emptyText={t('rules.emptyText')}
        />
      </div>
      {dialog && <EntitlementModal rule={dialog.rule} onClose={() => setDialog(undefined)} />}
    </>
  );
}
export { EntitlementsPage as Component };
