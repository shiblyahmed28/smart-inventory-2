import { App, Button, Table, Tabs, Tag } from 'antd';
import type { TableColumnsType } from 'antd';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate } from 'react-router';
import {
  useDownload,
  useExecutions,
  useReports,
  useSavedReportActions,
  useSavedReports,
} from '@/api/reports';
import type { Execution, ReportInfo, SavedReport } from '@/api/reports';
import { useCan } from '@/auth/useCan';
import { formatDateTime } from '@/components/datetime';
import { PageHead } from '@/components/PageHead';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { localizeDigits } from '@/i18n/digits';
import { nameOf } from './names';
import { Snapshots } from './Snapshots';

export type ReportsTab = 'reports' | 'saved' | 'history' | 'snapshots';
const PATHS: Record<ReportsTab, string> = {
  reports: '/reports',
  saved: '/reports/saved',
  history: '/reports/history',
  snapshots: '/reports/snapshots',
};
const STATUS_COLOR = {
  QUEUED: 'default',
  RUNNING: 'processing',
  DONE: 'success',
  FAILED: 'error',
} as const;

function Failed({ retry }: { retry: () => unknown }) {
  const { t } = useTranslation('analytics');
  return <ErrorState title={t('report.loadError')} onRetry={() => void retry()} />;
}

function ReportList() {
  const { t, i18n } = useTranslation('analytics');
  const reports = useReports();
  if (reports.isPending) return <LoadingState />;
  if (reports.isError) return <Failed retry={reports.refetch} />;
  if (!reports.data.results.length)
    return <EmptyState title={t('report.none')} text={t('report.noneText')} />;
  return (
    <ul className="report-list">
      {reports.data.results.map((r) => (
        <li key={r.code}>
          <Link to={`/reports/run/${r.code}`}>{nameOf(r, i18n.language)}</Link>
        </li>
      ))}
    </ul>
  );
}

function Saved({ reports }: { reports: ReportInfo[] }) {
  const { t, i18n } = useTranslation('analytics');
  const saved = useSavedReports();
  const { remove } = useSavedReportActions();
  if (saved.isPending) return <LoadingState />;
  if (saved.isError) return <Failed retry={saved.refetch} />;
  const title = (code: string) => {
    const found = reports.find((r) => r.code === code);
    return found ? nameOf(found, i18n.language) : code;
  };
  const columns: TableColumnsType<SavedReport> = [
    {
      title: t('report.name'),
      key: 'name',
      render: (_, r) => <Link to={`/reports/run/${r.report}?saved=${r.id}`}>{r.name}</Link>,
    },
    { title: t('report.report'), key: 'report', render: (_, r) => title(r.report) },
    {
      title: '',
      key: 'remove',
      align: 'right',
      render: (_, r) => (
        <Button
          size="small"
          danger
          aria-label={t('report.removeNamed', { name: r.name })}
          onClick={() => remove.mutate(r.id)}
        >
          {t('report.remove')}
        </Button>
      ),
    },
  ];
  return (
    <Table<SavedReport>
      aria-label={t('report.tabs.saved')}
      rowKey="id"
      columns={columns}
      dataSource={saved.data.results}
      pagination={false}
      scroll={{ x: 'max-content' }}
      locale={{
        emptyText: <EmptyState title={t('report.noSaved')} text={t('report.noSavedText')} />,
      }}
    />
  );
}

function History({ reports }: { reports: ReportInfo[] }) {
  const { t, i18n } = useTranslation('analytics');
  const { message } = App.useApp();
  const lang = i18n.language;
  const executions = useExecutions();
  const download = useDownload();
  if (executions.isPending) return <LoadingState />;
  if (executions.isError) return <Failed retry={executions.refetch} />;
  const title = (code: string) => {
    const found = reports.find((r) => r.code === code);
    return found ? nameOf(found, lang) : code;
  };
  const columns: TableColumnsType<Execution> = [
    { title: t('report.when'), key: 'when', render: (_, r) => formatDateTime(r.created_at, lang) },
    { title: t('report.report'), key: 'report', render: (_, r) => title(r.report) },
    {
      title: t('report.formatColumn'),
      key: 'format',
      render: (_, r) => t(`report.format.${r.format}`),
    },
    {
      title: t('report.rows'),
      key: 'rows',
      align: 'right',
      render: (_, r) => localizeDigits(r.row_count, lang),
    },
    {
      title: t('report.status'),
      key: 'status',
      render: (_, r) => (
        <>
          <Tag color={STATUS_COLOR[r.status]}>{t(`report.statuses.${r.status}`)}</Tag>
          {r.failure && (
            <div className="muted">
              {t(`report.failures.${r.failure}`, t('report.failures.error'))}
            </div>
          )}
        </>
      ),
    },
    {
      title: '',
      key: 'download',
      align: 'right',
      // a small report was saved to the computer at once: nothing is kept for it
      render: (_, r) =>
        r.status === 'DONE' && r.kept ? (
          <Button
            size="small"
            loading={download.isPending && download.variables?.id === r.id}
            onClick={() =>
              download.mutate(r, { onError: () => void message.error(t('report.gone')) })
            }
          >
            {t('report.download')}
          </Button>
        ) : null,
    },
  ];
  return (
    <Table<Execution>
      aria-label={t('report.tabs.history')}
      rowKey="id"
      columns={columns}
      dataSource={executions.data.results}
      pagination={false}
      scroll={{ x: 'max-content' }}
      locale={{
        emptyText: <EmptyState title={t('report.noHistory')} text={t('report.noHistoryText')} />,
      }}
    />
  );
}

export function ReportsPage({ tab }: { tab: ReportsTab }) {
  const { t } = useTranslation('analytics');
  const navigate = useNavigate();
  const can = useCan();
  const reporting = can('analytics.report.view');
  const reports = useReports(reporting);
  const known = reports.data?.results ?? [];
  return (
    <>
      <PageHead title={t('report.title')} note={t('report.note')} />
      <div className="card">
        <Tabs
          className="report-tabs"
          activeKey={reporting ? tab : 'snapshots'}
          onChange={(key) => void navigate(PATHS[key as ReportsTab])}
          items={[
            ...(reporting
              ? [
                  { key: 'reports', label: t('report.tabs.reports'), children: <ReportList /> },
                  {
                    key: 'saved',
                    label: t('report.tabs.saved'),
                    children: <Saved reports={known} />,
                  },
                  {
                    key: 'history',
                    label: t('report.tabs.history'),
                    children: <History reports={known} />,
                  },
                ]
              : []),
            ...(can('analytics.snapshot.view')
              ? [
                  {
                    key: 'snapshots',
                    label: t('report.tabs.snapshots'),
                    children: <Snapshots />,
                  },
                ]
              : []),
          ]}
          destroyOnHidden
        />
      </div>
    </>
  );
}

export const Component = () => <ReportsPage tab="reports" />;
