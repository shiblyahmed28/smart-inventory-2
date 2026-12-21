import { formatDocNo } from '@/i18n/digits';
import { Button, Input, Segmented, Select, Tag } from 'antd';
import type { TableColumnsType } from 'antd';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate } from 'react-router';
import { REQUISITION_STATES, useRequisitions } from '@/api/requisitions';
import type { RequisitionRow } from '@/api/requisitions';
import { useCan } from '@/auth/useCan';
import { DataTable } from '@/components/DataTable';
import { formatDateTime } from '@/components/datetime';
import { PageHead } from '@/components/PageHead';
import { useDebounced } from '@/components/useDebounced';
import { useListState } from '@/components/useListState';
import { STATE_COLORS } from './common';

/** My requisitions, and every other one the reader may see. */
export default function RequisitionsPage() {
  const { t, i18n } = useTranslation('workflow');
  const lang = i18n.language;
  const can = useCan();
  const navigate = useNavigate();
  const list = useListState<{ state?: string; mine?: string }>({ mine: 'true' });
  const search = useDebounced(list.search.trim());
  const rows = useRequisitions({ ...list.params, search });

  const columns: TableColumnsType<RequisitionRow> = [
    {
      title: t('req.number'),
      key: 'number',
      render: (_, r) => (
        <>
          <Link className="mono" to={`/requisitions/${r.id}`}>
            {formatDocNo(r.number)}
          </Link>
          {r.purpose && <div className="muted">{r.purpose}</div>}
        </>
      ),
    },
    {
      title: t('req.date'),
      key: 'date',
      render: (_, r) => formatDateTime(r.submitted_at ?? r.created_at, lang),
    },
    { title: t('req.requester'), key: 'requester', dataIndex: 'requester_name' },
    { title: t('req.store'), key: 'store', dataIndex: 'warehouse_code' },
    {
      title: t('req.priority'),
      key: 'priority',
      render: (_, r) => t(`req.priorities.${r.priority}`),
    },
    {
      title: t('req.status'),
      key: 'state',
      render: (_, r) => <Tag color={STATE_COLORS[r.state]}>{t(`req.states.${r.state}`)}</Tag>,
    },
  ];

  return (
    <>
      <PageHead
        title={t('req.title')}
        note={t('req.note')}
        actions={
          can('workflow.requisition.create') && (
            <Button type="primary" onClick={() => navigate('/requisitions/new')}>
              {t('req.new')}
            </Button>
          )
        }
      />
      <div className="card stack">
        <div className="import-options doc-head">
          <Segmented
            aria-label={t('req.whose')}
            value={list.filters.mine ? 'mine' : 'all'}
            onChange={(v) => list.setFilter('mine', v === 'mine' ? 'true' : undefined)}
            options={[
              { value: 'mine', label: t('req.mine') },
              { value: 'all', label: t('req.all') },
            ]}
          />
          <Input
            aria-label={t('req.search')}
            placeholder={t('req.search')}
            value={list.search}
            onChange={(e) => list.setSearch(e.target.value)}
          />
          <Select
            aria-label={t('req.status')}
            placeholder={t('req.status')}
            allowClear
            value={list.filters.state}
            onChange={(v: string | undefined) => list.setFilter('state', v)}
            options={REQUISITION_STATES.map((v) => ({ value: v, label: t(`req.states.${v}`) }))}
          />
        </div>
        <DataTable<RequisitionRow>
          caption={t('req.title')}
          rowKey={(r) => r.id}
          columns={columns}
          rows={rows.data?.results}
          total={rows.data?.count ?? 0}
          state={list.table}
          onChange={list.setTable}
          loading={rows.isFetching}
          error={rows.error}
          onRetry={() => void rows.refetch()}
          emptyTitle={t('req.empty')}
          emptyText={t('req.emptyText')}
        />
      </div>
    </>
  );
}
export { RequisitionsPage as Component };
