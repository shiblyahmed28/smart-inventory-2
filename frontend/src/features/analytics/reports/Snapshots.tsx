import { App, Button, Modal, Space, Table } from 'antd';
import type { TableColumnsType } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSnapshotLines, useSnapshots, useStatement } from '@/api/snapshots';
import type { Snapshot, SnapshotLine } from '@/api/snapshots';
import { formatDateTime } from '@/components/datetime';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { formatMoney, formatQty } from '@/i18n/decimal';
import { localizeDigits } from '@/i18n/digits';

const PAGE_SIZE = 50;

export function monthName(snapshot: Snapshot, language: string): string {
  return new Intl.DateTimeFormat(language === 'bn' ? 'bn-BD' : 'en-GB', {
    month: 'long',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(new Date(`${snapshot.period_start}T00:00:00Z`));
}

export function Snapshots() {
  const { t, i18n } = useTranslation('analytics');
  const lang = i18n.language;
  const { message } = App.useApp();
  const snapshots = useSnapshots();
  const statement = useStatement();
  const [shown, setShown] = useState<Snapshot | null>(null);
  if (snapshots.isPending) return <LoadingState />;
  if (snapshots.isError)
    return <ErrorState title={t('report.loadError')} onRetry={() => void snapshots.refetch()} />;

  const download = (snapshot: Snapshot, file: 'pdf' | 'xlsx') =>
    statement.mutate(
      { snapshot, file, language: lang },
      { onError: () => void message.error(t('snapshot.failed')) },
    );
  const columns: TableColumnsType<Snapshot> = [
    { title: t('snapshot.month'), key: 'month', render: (_, r) => monthName(r, lang) },
    {
      title: t('snapshot.taken'),
      key: 'taken',
      render: (_, r) => formatDateTime(r.taken_at, lang),
    },
    ...(snapshots.data.money
      ? [
          {
            title: t('snapshot.value'),
            key: 'value',
            align: 'right' as const,
            render: (_: unknown, r: Snapshot) => formatMoney(r.closing_value ?? '0', lang),
          },
        ]
      : []),
    {
      title: '',
      key: 'actions',
      align: 'right',
      render: (_, r) => (
        <Space wrap>
          <Button size="small" onClick={() => setShown(r)}>
            {t('snapshot.lines')}
          </Button>
          {(['pdf', 'xlsx'] as const).map((file) => (
            <Button
              key={file}
              size="small"
              loading={
                statement.isPending &&
                statement.variables?.file === file &&
                statement.variables.snapshot.id === r.id
              }
              onClick={() => download(r, file)}
            >
              {t(`snapshot.${file}`)}
            </Button>
          ))}
        </Space>
      ),
    },
  ];
  return (
    <>
      <p className="muted">{t('snapshot.note')}</p>
      <Table<Snapshot>
        aria-label={t('report.tabs.snapshots')}
        rowKey="id"
        columns={columns}
        dataSource={snapshots.data.results}
        pagination={false}
        scroll={{ x: 'max-content' }}
        locale={{
          emptyText: <EmptyState title={t('snapshot.empty')} text={t('snapshot.emptyText')} />,
        }}
      />
      {shown && (
        <Lines snapshot={shown} money={snapshots.data.money} onClose={() => setShown(null)} />
      )}
    </>
  );
}

function Lines({
  snapshot,
  money,
  onClose,
}: {
  snapshot: Snapshot;
  money: boolean;
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation('analytics');
  const lang = i18n.language;
  const [page, setPage] = useState(1);
  const lines = useSnapshotLines(snapshot.id, page, PAGE_SIZE);
  const quantity = (key: 'opening_qty' | 'in_qty' | 'out_qty' | 'closing_qty', title: string) => ({
    title,
    key,
    align: 'right' as const,
    render: (_: unknown, r: SnapshotLine) => formatQty(r[key], lang, r.unit_code),
  });
  const columns: TableColumnsType<SnapshotLine> = [
    { title: t('snapshot.warehouse'), key: 'warehouse', dataIndex: 'warehouse_code' },
    {
      title: t('snapshot.item'),
      key: 'item',
      render: (_, r) => (
        <>
          <span className="mono">{r.sku}</span>{' '}
          {(lang === 'bn' && r.item_name_bn) || r.item_name_en}
        </>
      ),
    },
    { title: t('snapshot.unit'), key: 'unit', dataIndex: 'unit_code' },
    quantity('opening_qty', t('snapshot.opening')),
    quantity('in_qty', t('snapshot.in')),
    quantity('out_qty', t('snapshot.out')),
    quantity('closing_qty', t('snapshot.closing')),
    ...(money
      ? [
          {
            title: t('snapshot.value'),
            key: 'value',
            align: 'right' as const,
            render: (_: unknown, r: SnapshotLine) => formatMoney(r.closing_value ?? '0', lang),
          },
        ]
      : []),
  ];
  return (
    <Modal
      open
      width={960}
      title={t('snapshot.linesOf', { month: monthName(snapshot, lang) })}
      footer={null}
      onCancel={onClose}
    >
      {lines.isError ? (
        <ErrorState title={t('report.loadError')} onRetry={() => void lines.refetch()} />
      ) : (
        <Table<SnapshotLine>
          size="small"
          aria-label={t('snapshot.linesOf', { month: monthName(snapshot, lang) })}
          rowKey={(r) => `${r.warehouse_code}-${r.sku}`}
          columns={columns}
          dataSource={lines.data?.results ?? []}
          loading={lines.isFetching}
          scroll={{ x: 'max-content' }}
          pagination={{
            current: page,
            pageSize: PAGE_SIZE,
            total: lines.data?.count ?? 0,
            showSizeChanger: false,
            hideOnSinglePage: true,
            onChange: setPage,
            itemRender: (n, type, element) =>
              type === 'page' ? <a>{localizeDigits(n, lang)}</a> : element,
          }}
        />
      )}
    </Modal>
  );
}
