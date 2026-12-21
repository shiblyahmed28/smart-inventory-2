import { Form, Input, InputNumber } from 'antd';
import { useTranslation } from 'react-i18next';
import { useCustomFields } from '@/api/masterdata';
import type { Supplier } from '@/api/masterdata';
import { AttachmentList } from '@/components/AttachmentList';
import { CustomFieldInputs, customFieldBody } from './CustomFieldInputs';
import { MasterListPage } from './MasterListPage';

function SupplierFields() {
  const { t } = useTranslation('masterdata');
  const custom = useCustomFields('SUPPLIER');
  return (
    <>
      <Form.Item name="contact_person" label={t('suppliers.contact')}>
        <Input maxLength={200} />
      </Form.Item>
      <div className="form-grid">
        <Form.Item name="phone" label={t('phone')}>
          <Input maxLength={30} />
        </Form.Item>
        <Form.Item name="mobile" label={t('suppliers.mobile')}>
          <Input maxLength={30} />
        </Form.Item>
      </div>
      <Form.Item
        name="email"
        label={t('email')}
        rules={[{ type: 'email', message: t('form.email', { ns: 'common' }) }]}
      >
        <Input maxLength={254} type="email" />
      </Form.Item>
      <Form.Item name="address" label={t('address')}>
        <Input.TextArea rows={2} />
      </Form.Item>
      <div className="form-grid">
        <Form.Item name="tin" label={t('suppliers.tin')}>
          <Input maxLength={30} />
        </Form.Item>
        <Form.Item name="bin_no" label={t('suppliers.bin')}>
          <Input maxLength={30} />
        </Form.Item>
      </div>
      <Form.Item name="rating" label={t('suppliers.rating')} extra={t('suppliers.ratingHint')}>
        <InputNumber min={1} max={5} precision={0} style={{ width: 120 }} />
      </Form.Item>
      <CustomFieldInputs fields={custom.fields} />
    </>
  );
}

/** Suppliers: contact details, TIN / BIN, a manual 1–5 rating and the organization's own custom fields.
 * No bank account numbers are kept (D-046). */
export function SuppliersPage() {
  const { t } = useTranslation('masterdata');
  const custom = useCustomFields('SUPPLIER');
  return (
    <MasterListPage<Supplier>
      cfg={{
        resource: 'suppliers',
        i18n: 'suppliers',
        manage: 'masterdata.supplier.manage',
        columns: [
          { title: t('suppliers.contact'), dataIndex: 'contact_person', key: 'contact_person' },
          { title: t('phone'), dataIndex: 'phone', key: 'phone' },
          { title: t('email'), dataIndex: 'email', key: 'email' },
          {
            title: t('suppliers.rating'),
            dataIndex: 'rating',
            key: 'rating',
            sorter: false,
            render: (rating: number | null) => rating ?? '—',
          },
        ],
        hiddenByDefault: ['email'],
        fields: () => <SupplierFields />,
        toBody: (values) => {
          const { custom_fields: custom_values, ...rest } = values;
          return {
            ...rest,
            rating: rest.rating ?? null,
            custom_fields: customFieldBody(custom_values as Record<string, unknown>, custom.fields),
          };
        },
        extras: (row) => <AttachmentList ownerType="masterdata.supplier" ownerId={row.id} />,
      }}
    />
  );
}
export { SuppliersPage as Component };
