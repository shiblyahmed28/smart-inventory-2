import { Form, Input, InputNumber, Select, Switch } from 'antd';
import { useTranslation } from 'react-i18next';
import { TRACKING_MODES } from '@/api/masterdata';
import type { ItemType } from '@/api/masterdata';
import { MasterListPage } from './MasterListPage';
import { CategoryTreeSelect, UomSelect } from './selects';

/** Item types: the defaults an item gets when it is created (tracking mode, unit, category, returnable). */
export function ItemTypesPage() {
  const { t } = useTranslation('masterdata');
  return (
    <MasterListPage<ItemType>
      cfg={{
        resource: 'item-types',
        i18n: 'itemTypes',
        manage: 'masterdata.category.manage',
        newValues: { default_tracking_mode: 'BULK', is_returnable_default: false },
        columns: [
          {
            title: t('tracking'),
            key: 'default_tracking_mode',
            render: (_, r) => t(`trackingModes.${r.default_tracking_mode}`),
          },
          {
            title: t('returnable'),
            key: 'is_returnable_default',
            render: (_, r) => (r.is_returnable_default ? t('yes', { ns: 'common' }) : '—'),
          },
          {
            title: t('skuPrefix'),
            key: 'sku_prefix',
            render: (_, r) => (r.sku_prefix ? <span className="mono">{r.sku_prefix}</span> : '—'),
          },
        ],
        fields: () => (
          <>
            <Form.Item name="default_tracking_mode" label={t('tracking')} extra={t('trackingHint')}>
              <Select
                options={TRACKING_MODES.map((m) => ({ value: m, label: t(`trackingModes.${m}`) }))}
              />
            </Form.Item>
            <Form.Item name="default_uom" label={t('defaultUom')}>
              <UomSelect />
            </Form.Item>
            <Form.Item name="default_category" label={t('defaultCategory')}>
              <CategoryTreeSelect />
            </Form.Item>
            <Form.Item name="is_returnable_default" label={t('returnable')} valuePropName="checked">
              <Switch />
            </Form.Item>
            <Form.Item name="custody_days" label={t('custodyDays')} extra={t('custodyDaysHint')}>
              <InputNumber min={1} max={3650} precision={0} />
            </Form.Item>
            <Form.Item name="sku_prefix" label={t('skuPrefix')} extra={t('skuPrefixHint')}>
              <Input maxLength={20} className="mono" />
            </Form.Item>
          </>
        ),
        toBody: (values) => ({
          ...values,
          default_uom: values.default_uom ?? null,
          default_category: values.default_category ?? null,
          custody_days: values.custody_days ?? null,
          sku_prefix: values.sku_prefix ?? '',
        }),
      }}
    />
  );
}
export { ItemTypesPage as Component };
