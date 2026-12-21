import { Form, Input, InputNumber } from 'antd';
import { useTranslation } from 'react-i18next';
import type { Dimension } from '@/api/pools';
import { MasterListPage } from './MasterListPage';

function SortField() {
  const { t } = useTranslation('masterdata');
  return (
    <Form.Item name="sort" label={t('sortOrder')}>
      <InputNumber min={0} max={100000} precision={0} style={{ width: '100%' }} />
    </Form.Item>
  );
}

function PoolFields() {
  const { t } = useTranslation('masterdata');
  return (
    <>
      <SortField />
      <Form.Item name="color" label={t('poolColor')} extra={t('poolColorHint')}>
        <Input maxLength={7} className="mono" />
      </Form.Item>
    </>
  );
}

function GradeFields() {
  const { t } = useTranslation('masterdata');
  return (
    <>
      <SortField />
      <Form.Item name="value_factor" label={t('valueFactor')} extra={t('valueFactorHint')}>
        <InputNumber min="0" max="999" stringMode style={{ width: '100%' }} />
      </Form.Item>
    </>
  );
}

/** Stock pools: what stock is held for (CR-101). */
export function Component() {
  return (
    <MasterListPage<Dimension>
      cfg={{
        resource: 'stock-pools',
        i18n: 'stockPools',
        manage: 'inventory.pool.manage',
        fields: () => <PoolFields />,
        newValues: { sort: 0, color: '' },
      }}
    />
  );
}

/** Stock grades: the condition stock is in (CR-101). */
export function GradesPage() {
  return (
    <MasterListPage<Dimension>
      cfg={{
        resource: 'stock-grades',
        i18n: 'stockGrades',
        manage: 'inventory.pool.manage',
        fields: () => <GradeFields />,
        newValues: { sort: 0, value_factor: '1' },
      }}
    />
  );
}
