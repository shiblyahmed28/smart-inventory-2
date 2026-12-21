import { formatDocNo } from '@/i18n/digits';
import { Button, Input, Select, Space, Tag } from 'antd';
import type { TableColumnsType } from 'antd';
import { useTranslation } from 'react-i18next';
import { Link, useLocation, useNavigate } from 'react-router';
import { useDocuments } from '@/api/documents';
import type { DocKind, DocumentRow } from '@/api/documents';
import { useCan } from '@/auth/useCan';
import { DataTable } from '@/components/DataTable';
import { formatDateTime } from '@/components/datetime';
import { ExportButton } from '@/components/ExportButton';
import { MoneyText } from '@/components/MoneyText';
import { PageHead } from '@/components/PageHead';
import { useDebounced } from '@/components/useDebounced';
import { useListState } from '@/components/useListState';
import { WarehousePicker } from '@/components/WarehousePicker';
import { KINDS } from './config';

/** The report behind a list, for the kinds that have one. */
const REGISTERS: Partial<Record<DocKind, string>> = {
  'stock-in': 'receipts_register',
  'stock-out': 'issues_register',
};

/** The documents of one kind, newest first. */
export default function DocumentsPage() {
  const config = KINDS[useLocation().pathname.split('/')[1] as DocKind] ?? KINDS['stock-in'];
  const { kind } = config;
  const { t, i18n } = useTranslation('inventory');
  const lang = i18n.language;
  const can = useCan();
  const navigate = useNavigate();
  const list = useListState<{ state?: string; warehouse?: string }>({});
  const search = useDebounced(list.search.trim());
  const rows = useDocuments(kind, { ...list.params, search });
  const party = (row: DocumentRow) =>
    (lang === 'bn' && (row.counterparty_name_bn || row.supplier_name_bn)) ||
    row.counterparty_name_en ||
    row.supplier_name_en ||
    '—';

  const columns: TableColumnsType<DocumentRow> = [
    {
      title: t('columns.number'),
      key: 'number',
      render: (_, row) => (
        <Link className="mono" to={`/${kind}/${row.id}`}>
          {formatDocNo(row.number) || t('states.DRAFT')}
        </Link>
      ),
    },
    {
      title: t('doc.date'),
      key: 'date',
      render: (_, row) => formatDateTime(row.posted_at ?? row.created_at, lang),
    },
    { title: t('columns.warehouse'), key: 'warehouse', dataIndex: 'warehouse_code' },
    ...(config.party !== 'none' || config.supplier
      ? [
          {
            title: t('doc.partyColumn'),
            key: 'party',
            render: (_: unknown, r: DocumentRow) => party(r),
          },
        ]
      : []),
    ...(config.reason
      ? [
          {
            title: t('doc.reason'),
            key: 'reason',
            render: (_: unknown, r: DocumentRow) => t(`reasons.${r.reason_code}`, r.reason_code),
          },
        ]
      : [{ title: t('doc.reference'), key: 'reference', dataIndex: 'reference_no' }]),
    {
      title: t('columns.status'),
      key: 'state',
      render: (_, row) => (
        <Tag color={row.state === 'POSTED' && !row.reversed ? 'success' : 'default'}>
          {row.reversed ? t('states.REVERSED') : t(`states.${row.state}`)}
        </Tag>
      ),
    },
    {
      title: t('columns.value'),
      key: 'value',
      align: 'right',
      render: (_, row) => <MoneyText value={row.total_value} />,
    },
  ];

  return (
    <>
      <PageHead
        title={t(`doc.titles.${kind}`)}
        note={t(`doc.notes.${kind}`)}
        actions={
          <Space wrap>
            {REGISTERS[kind] && (
              <ExportButton
                report={REGISTERS[kind]}
                filters={{
                  warehouses: list.filters.warehouse ? [list.filters.warehouse] : undefined,
                }}
                blocked={
                  search || (list.filters.state && list.filters.state !== 'POSTED')
                    ? t('report.blockedFilters', { ns: 'analytics' })
                    : undefined
                }
              />
            )}
            {can(config.permission) && (
              <Button type="primary" onClick={() => navigate(`/${kind}/new`)}>
                {t(`doc.new.${kind}`)}
              </Button>
            )}
          </Space>
        }
      />
      <div className="card stack">
        <div className="import-options">
          <Input
            aria-label={t('doc.search')}
            placeholder={t('doc.search')}
            value={list.search}
            onChange={(e) => list.setSearch(e.target.value)}
          />
          <WarehousePicker
            placeholder={t('doc.warehouse')}
            activeOnly={false}
            value={list.filters.warehouse ?? null}
            onChange={(id: string | null) => list.setFilter('warehouse', id ?? undefined)}
          />
          <Select
            aria-label={t('columns.status')}
            placeholder={t('columns.status')}
            allowClear
            style={{ minWidth: 160 }}
            value={list.filters.state}
            onChange={(v: string | undefined) => list.setFilter('state', v)}
            options={['DRAFT', 'POSTED', 'CANCELLED'].map((v) => ({
              value: v,
              label: t(`states.${v}`),
            }))}
          />
        </div>
        <DataTable<DocumentRow>
          caption={t(`doc.titles.${kind}`)}
          rowKey={(row) => row.id}
          columns={columns}
          rows={rows.data?.results}
          total={rows.data?.count ?? 0}
          state={list.table}
          onChange={list.setTable}
          loading={rows.isFetching}
          error={rows.error}
          onRetry={() => void rows.refetch()}
          emptyTitle={t('doc.empty')}
          emptyText={t('doc.emptyText')}
        />
      </div>
    </>
  );
}
export { DocumentsPage as Component };
