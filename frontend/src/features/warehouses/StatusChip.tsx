import { Tag } from 'antd';
import { useTranslation } from 'react-i18next';
import type { OperationalStatus } from '@/api/warehouses';

const COLOR: Record<OperationalStatus, string> = {
  ACTIVE: 'success',
  MAINTENANCE: 'warning',
  BLOCKED: 'error',
  INACTIVE: 'default',
};

/** The status of a warehouse or a location, in the language of the page. */
export function StatusChip({ status }: { status: OperationalStatus }) {
  const { t } = useTranslation('warehouses');
  return <Tag color={COLOR[status]}>{t(`status.${status}`)}</Tag>;
}
