import { Alert, Drawer, Result, Spin, Table } from 'antd';
import { useTranslation } from 'react-i18next';
import { useClearance } from '@/api/custody';
import { errorText } from '@/api/errors';
import { custodyColumns } from './columns';

/** What one employee still holds: the clearance check before they leave. */
export function EmployeeCustody({
  employee,
  name,
  onClose,
}: {
  employee: string;
  name: string;
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation('workflow');
  const clearance = useClearance(employee);
  const data = clearance.data;
  return (
    <Drawer open size="large" title={t('custody.of', { name })} onClose={onClose}>
      {clearance.isLoading && <Spin />}
      {clearance.error && <Alert type="error" showIcon title={errorText(clearance.error)} />}
      {data?.clear && <Result status="success" title={t('custody.clear')} />}
      {data && !data.clear && (
        <div className="stack">
          <Alert type="warning" showIcon title={t('custody.notClear')} />
          <Table
            rowKey="id"
            size="small"
            scroll={{ x: true }}
            pagination={false}
            columns={custodyColumns(t, i18n.language)}
            dataSource={data.items}
          />
        </div>
      )}
    </Drawer>
  );
}
