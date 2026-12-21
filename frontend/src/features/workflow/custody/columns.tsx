import { formatDocNo } from '@/i18n/digits';
import { Tag } from 'antd';
import type { TableColumnsType } from 'antd';
import type { TFunction } from 'i18next';
import type { CustodyRow } from '@/api/custody';
import { formatDateTime } from '@/components/datetime';
import { formatDay } from '@/features/inventory/common';
import { formatQty } from '@/i18n/decimal';

export const holderName = (row: CustodyRow, language: string) =>
  (language === 'bn' && row.holder_name_bn) || row.holder_name_en;

export const itemName = (row: CustodyRow, language: string) =>
  (language === 'bn' && row.item_name_bn) || row.item_name_en;

export function custodyColumns(
  t: TFunction<'workflow'>,
  language: string,
): TableColumnsType<CustodyRow> {
  return [
    {
      title: t('custody.item'),
      key: 'item',
      render: (_, r) => (
        <>
          <div>{itemName(r, language)}</div>
          <div className="muted mono">
            {[r.item_code, r.oid, r.lot_no].filter(Boolean).join(' · ')}
          </div>
        </>
      ),
    },
    {
      title: t('custody.outstanding'),
      key: 'outstanding',
      align: 'right',
      render: (_, r) => `${formatQty(r.outstanding, language, r.unit_code)} ${r.unit_code}`,
    },
    { title: t('custody.store'), key: 'store', dataIndex: 'warehouse_code' },
    {
      title: t('custody.since'),
      key: 'since',
      render: (_, r) => (
        <>
          <div>{formatDateTime(r.received_at, language)}</div>
          <div className="muted mono">{formatDocNo(r.issue_number)}</div>
        </>
      ),
    },
    {
      title: t('custody.due'),
      key: 'due_date',
      render: (_, r) => (
        <>
          {r.due_date ? formatDay(r.due_date, language) : t('custody.noDue')}{' '}
          {r.overdue && <Tag color="error">{t('custody.overdue')}</Tag>}
        </>
      ),
    },
  ];
}
