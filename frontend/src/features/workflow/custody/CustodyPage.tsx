import { formatDocNo } from '@/i18n/digits';
import { App as AntApp, Button, Input, Select, Space, Switch } from 'antd';
import type { TableColumnsType } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';
import { CUSTODY_STATES, useCustody } from '@/api/custody';
import type { CustodyRow } from '@/api/custody';
import { DataTable } from '@/components/DataTable';
import { PageHead } from '@/components/PageHead';
import { useDebounced } from '@/components/useDebounced';
import { useListState } from '@/components/useListState';
import { formatQty } from '@/i18n/decimal';
import { custodyColumns, holderName } from './columns';
import { CustodyActionModal } from './CustodyActionModal';
import type { CustodyStep } from './CustodyActionModal';

/** The custody register: who holds which returnable thing, and what is late. */
export default function CustodyPage() {
  const { t, i18n } = useTranslation('workflow');
  const lang = i18n.language;
  const { message } = AntApp.useApp();
  // an approver arrives with the write-off's number to see what it is about
  const [query] = useSearchParams();
  const list = useListState<{ state?: string; overdue?: string }>(
    { state: 'OPEN' },
    query.get('search') ?? '',
  );
  const search = useDebounced(list.search.trim());
  const rows = useCustody({ ...list.params, search });
  const [dialog, setDialog] = useState<{ row: CustodyRow; step: CustodyStep } | null>(null);

  const columns: TableColumnsType<CustodyRow> = [
    { title: t('custody.holder'), key: 'holder', render: (_, r) => holderName(r, lang) },
    ...custodyColumns(t, lang),
    {
      title: t('custody.status'),
      key: 'state',
      render: (_, r) => (
        <>
          <div>{t(`custody.states.${r.state}`)}</div>
          {r.waiting_write_offs.map((x) => (
            <div key={x.number} className="muted">
              {t('custody.waiting', {
                number: formatDocNo(x.number),
                qty: formatQty(x.qty, lang, r.unit_code),
                reason: x.reason,
              })}
            </div>
          ))}
        </>
      ),
    },
    {
      title: '',
      key: 'actions',
      render: (_, r) =>
        r.state === 'OPEN' && (
          <Space wrap>
            <Button size="small" onClick={() => setDialog({ row: r, step: 'transfer' })}>
              {t('custody.actions.transfer')}
            </Button>
            <Button size="small" danger onClick={() => setDialog({ row: r, step: 'write-off' })}>
              {t('custody.actions.write-off')}
            </Button>
          </Space>
        ),
    },
  ];

  return (
    <>
      <PageHead title={t('custody.title')} note={t('custody.note')} />
      <div className="card stack">
        <div className="import-options doc-head">
          <Input
            aria-label={t('custody.search')}
            placeholder={t('custody.search')}
            value={list.search}
            onChange={(e) => list.setSearch(e.target.value)}
          />
          <Select
            aria-label={t('custody.status')}
            placeholder={t('custody.status')}
            allowClear
            value={list.filters.state}
            onChange={(v: string | undefined) => list.setFilter('state', v)}
            options={CUSTODY_STATES.map((v) => ({ value: v, label: t(`custody.states.${v}`) }))}
          />
          <Space>
            <Switch
              id="custody-overdue"
              checked={list.filters.overdue === 'true'}
              onChange={(on) => list.setFilter('overdue', on ? 'true' : undefined)}
            />
            <label htmlFor="custody-overdue">{t('custody.onlyOverdue')}</label>
          </Space>
        </div>
        <DataTable<CustodyRow>
          caption={t('custody.title')}
          rowKey={(r) => r.id}
          columns={columns}
          rows={rows.data?.results}
          total={rows.data?.count ?? 0}
          state={list.table}
          onChange={list.setTable}
          loading={rows.isFetching}
          error={rows.error}
          onRetry={() => void rows.refetch()}
          emptyTitle={t('custody.empty')}
          emptyText={t('custody.emptyText')}
        />
      </div>
      {dialog && (
        <CustodyActionModal
          {...dialog}
          onClose={() => setDialog(null)}
          onDone={(step) => {
            setDialog(null);
            void message.success(t(`custody.done.${step}`));
          }}
        />
      )}
    </>
  );
}
export { CustodyPage as Component };
