import { App, Checkbox, Modal, Table } from 'antd';
import type { TableColumnsType } from 'antd';
import { useTranslation } from 'react-i18next';
import { errorText } from '@/api/errors';
import { useReportAccess, useSetReportAccess } from '@/api/reportAccess';
import type { AccessRow, ReportAction } from '@/api/reportAccess';
import { ErrorState, LoadingState } from '@/components/states';

/** Who may see this report and take it away as a file, role by role. */
export function AccessDialog({
  code,
  actions,
  onClose,
}: {
  code: string;
  actions: ReportAction[];
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation('analytics');
  const { message } = App.useApp();
  const found = useReportAccess(code);
  const set = useSetReportAccess(code);
  const name = (r: AccessRow) => (i18n.language === 'bn' && r.name_bn) || r.name_en;

  // exporting needs viewing: ticking an export ticks view, unticking view unticks the rest
  const toggle = (row: AccessRow, action: ReportAction, on: boolean) => {
    const wanted = new Set(row.actions);
    if (on) wanted.add(action).add('view');
    else if (action === 'view') wanted.clear();
    else wanted.delete(action);
    set.mutate(
      { role: row.role, actions: [...wanted] },
      { onError: (error) => void message.error(errorText(error)) },
    );
  };

  const columns: TableColumnsType<AccessRow> = [
    { title: t('access.role'), key: 'role', render: (_, r) => name(r) },
    ...actions.map((action) => ({
      title: t(`access.${action}`),
      key: action,
      align: 'center' as const,
      render: (_: unknown, r: AccessRow) => (
        <Checkbox
          aria-label={`${name(r)}: ${t(`access.${action}`)}`}
          checked={r.actions.includes(action)}
          disabled={set.isPending}
          onChange={(e) => toggle(r, action, e.target.checked)}
        />
      ),
    })),
  ];

  return (
    <Modal open title={t('access.title')} footer={null} width={640} onCancel={onClose}>
      <p className="muted">{t('access.note')}</p>
      {found.isLoading && <LoadingState />}
      {found.isError && (
        <ErrorState title={t('report.loadError')} onRetry={() => void found.refetch()} />
      )}
      {found.data && (
        <Table<AccessRow>
          size="small"
          rowKey="role"
          columns={columns}
          dataSource={found.data.results}
          pagination={false}
          scroll={{ x: 'max-content' }}
        />
      )}
    </Modal>
  );
}
