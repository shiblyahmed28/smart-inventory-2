import { Form, Select, Switch } from 'antd';
import { Tabs } from 'antd';
import { useTranslation } from 'react-i18next';
import { UOM_CLASSES } from '@/api/masterdata';
import type { Uom } from '@/api/masterdata';
import { ConversionsTab } from './ConversionsTab';
import { MasterListPage } from './MasterListPage';
import { Input } from 'antd';

/** Units of measure and the rules that convert between them. */
export function UnitsPage() {
  const { t } = useTranslation('masterdata');
  return (
    <Tabs
      items={[
        {
          key: 'units',
          label: t('units.tab'),
          children: (
            <MasterListPage<Uom>
              cfg={{
                resource: 'uoms',
                i18n: 'units',
                manage: 'masterdata.uom.manage',
                newValues: {
                  uom_class: 'COUNT',
                  decimals_allowed: false,
                  display_format: 'decimal',
                },
                columns: [
                  { title: t('units.symbol'), dataIndex: 'symbol', key: 'symbol' },
                  {
                    title: t('units.class'),
                    key: 'uom_class',
                    render: (_, r) => t(`units.classes.${r.uom_class}`),
                  },
                  {
                    title: t('units.decimals'),
                    key: 'decimals_allowed',
                    render: (_, r) => (r.decimals_allowed ? t('yes', { ns: 'common' }) : '—'),
                  },
                ],
                fields: ({ editing }) => (
                  <>
                    <Form.Item name="symbol" label={t('units.symbol')}>
                      <Input maxLength={20} />
                    </Form.Item>
                    <Form.Item
                      name="uom_class"
                      label={t('units.class')}
                      extra={editing ? t('units.classFixed') : t('units.classHint')}
                    >
                      <Select
                        disabled={Boolean(editing)}
                        options={UOM_CLASSES.map((c) => ({
                          value: c,
                          label: t(`units.classes.${c}`),
                        }))}
                      />
                    </Form.Item>
                    <Form.Item
                      name="decimals_allowed"
                      label={t('units.decimals')}
                      valuePropName="checked"
                      extra={t('units.decimalsHint')}
                    >
                      <Switch />
                    </Form.Item>
                    <Form.Item
                      name="display_format"
                      label={t('units.format')}
                      extra={t('units.formatHint')}
                    >
                      <Select
                        options={(['decimal', 'ft-in'] as const).map((f) => ({
                          value: f,
                          label: t(`units.formats.${f}`),
                        }))}
                      />
                    </Form.Item>
                  </>
                ),
                toBody: (values, editing) => {
                  const { uom_class: kind, ...rest } = values;
                  return editing ? rest : { ...rest, uom_class: kind };
                },
              }}
            />
          ),
        },
        { key: 'conversions', label: t('conversions.tab'), children: <ConversionsTab /> },
      ]}
    />
  );
}
export { UnitsPage as Component };
