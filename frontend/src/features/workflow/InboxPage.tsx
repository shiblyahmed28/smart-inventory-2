import { Select } from 'antd';
import type { TableColumnsType } from 'antd';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { DOCUMENT_TYPES, useInbox } from '@/api/approvals';
import type { ApprovalRow } from '@/api/approvals';
import { ApprovalActions } from '@/components/ApprovalActions';
import { DataTable } from '@/components/DataTable';
import { formatDateTime } from '@/components/datetime';
import { PageHead } from '@/components/PageHead';
import { useListState } from '@/components/useListState';
import { localizeDigits, formatDocNo } from '@/i18n/digits';

/** What waits for my approval, oldest first. */
export default function InboxPage() {
  const { t, i18n } = useTranslation('workflow');
  const lang = i18n.language;
  const list = useListState({ document_type: undefined as string | undefined });
  const found = useInbox(list.params);

  const columns: TableColumnsType<ApprovalRow> = [
    {
      title: t('inbox.document'),
      key: 'document',
      render: (_, row) => (
        <>
          <Link className="mono" to={row.link}>
            {formatDocNo(row.document_number)}
          </Link>
          <div className="muted">{t(`types.${row.document_type}`)}</div>
        </>
      ),
    },
    { title: t('inbox.warehouse'), key: 'warehouse', render: (_, row) => row.warehouse_code },
    { title: t('inbox.requester'), key: 'requester', render: (_, row) => row.requester_name },
    {
      title: t('inbox.since'),
      key: 'since',
      render: (_, row) => formatDateTime(row.created_at, lang),
    },
    {
      title: t('inbox.step'),
      key: 'step',
      render: (_, row) =>
        t('inbox.stepOf', {
          step: localizeDigits(row.current_step + 1, lang),
          count: localizeDigits(row.step_count, lang),
        }),
    },
    {
      title: t('inbox.answer'),
      key: 'answer',
      render: (_, row) => <ApprovalActions approval={row} size="small" />,
    },
  ];

  return (
    <>
      <PageHead title={t('inbox.title')} note={t('inbox.note')} />
      <div className="card">
        <Select
          aria-label={t('inbox.filter')}
          placeholder={t('inbox.filter')}
          allowClear
          style={{ minWidth: 220, marginBottom: 12 }}
          value={list.filters.document_type}
          onChange={(value?: string) => list.setFilter('document_type', value)}
          options={DOCUMENT_TYPES.map((code) => ({ value: code, label: t(`types.${code}`) }))}
        />
        <DataTable<ApprovalRow>
          caption={t('inbox.title')}
          rowKey={(row) => row.id}
          columns={columns}
          rows={found.data?.results}
          total={found.data?.count ?? 0}
          state={list.table}
          onChange={list.setTable}
          loading={found.isLoading || found.isFetching}
          error={found.error}
          onRetry={() => void found.refetch()}
          emptyTitle={t('inbox.emptyTitle')}
          emptyText={t('inbox.emptyText')}
        />
      </div>
    </>
  );
}
export { InboxPage as Component };
