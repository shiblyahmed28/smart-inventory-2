import { Tag } from 'antd';
import { useTranslation } from 'react-i18next';

const COLORS = {
  active: 'success',
  inactive: 'default',
  warning: 'warning',
  danger: 'error',
  info: 'processing',
} as const;
export type Status = keyof typeof COLORS;

/** One look for every status chip; the label is always translated. */
export function StatusTag({ status, label }: { status: Status; label?: string }) {
  const { t } = useTranslation();
  return <Tag color={COLORS[status]}>{label ?? t(`status.${status}`)}</Tag>;
}

export const activeStatus = (isActive: boolean): Status => (isActive ? 'active' : 'inactive');
