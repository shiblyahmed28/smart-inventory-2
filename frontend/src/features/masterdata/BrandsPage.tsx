import { Form, Input } from 'antd';
import { useTranslation } from 'react-i18next';
import type { Brand } from '@/api/masterdata';
import { MasterListPage } from './MasterListPage';

function CountryField() {
  const { t } = useTranslation('masterdata');
  return (
    <Form.Item name="country" label={t('country')}>
      <Input maxLength={80} />
    </Form.Item>
  );
}

/** Brands. */
export function BrandsPage() {
  const { t } = useTranslation('masterdata');
  return (
    <MasterListPage<Brand>
      cfg={{
        resource: 'brands',
        i18n: 'brands',
        manage: 'masterdata.category.manage',
        columns: [{ title: t('country'), dataIndex: 'country', key: 'country' }],
        fields: () => <CountryField />,
      }}
    />
  );
}
export { BrandsPage as Component };

/** Manufacturers (same shape as brands). */
export function ManufacturersPage() {
  const { t } = useTranslation('masterdata');
  return (
    <MasterListPage<Brand>
      cfg={{
        resource: 'manufacturers',
        i18n: 'manufacturers',
        manage: 'masterdata.category.manage',
        columns: [{ title: t('country'), dataIndex: 'country', key: 'country' }],
        fields: () => <CountryField />,
      }}
    />
  );
}
