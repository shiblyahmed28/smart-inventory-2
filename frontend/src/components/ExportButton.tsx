import { App, Button, Dropdown } from 'antd';
import { useTranslation } from 'react-i18next';
import { useExport, useReports } from '@/api/reports';
import type { ReportFilters, ReportFormat } from '@/api/reports';
import { useCan } from '@/auth/useCan';

/**
 * "Export" on a list page: the report behind the page, with its default columns and the page's filters. Shown only to
 * who may export that report; the API checks it again. `blocked` says why the page's choice cannot be exported.
 */
export function ExportButton({
  report,
  filters,
  blocked,
}: {
  report: string;
  filters: ReportFilters;
  blocked?: string;
}) {
  const { t, i18n } = useTranslation('analytics');
  const { message } = App.useApp();
  const can = useCan();
  const allowed = can('analytics.report.view') && can('analytics.report.export');
  const found = useReports(allowed);
  const run = useExport(report);
  const formats = found.data?.results.find((r) => r.code === report)?.formats ?? [];
  if (!allowed || !formats.length) return null;

  const start = (format: ReportFormat) =>
    run.mutate(
      { format, language: i18n.language, mode: 'separate', filters },
      {
        onSuccess: (queued) => {
          // no link here: messages are drawn outside the router
          if (queued) void message.info(t('report.queuedHistory'));
        },
      },
    );

  return (
    <Dropdown
      trigger={['click']}
      disabled={Boolean(blocked)}
      menu={{
        items: formats.map((f) => ({ key: f, label: t(`report.format.${f}`) })),
        onClick: ({ key }) => start(key as ReportFormat),
      }}
    >
      <Button loading={run.isPending} disabled={Boolean(blocked)} title={blocked}>
        {t('report.export')}
      </Button>
    </Dropdown>
  );
}
