import { Alert, Button, Form, Input, InputNumber, Select, Space, Switch } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate, useParams } from 'react-router';
import {
  TRACKING_MODES,
  useAllRows,
  useCustomFields,
  useMasterActions,
  useRecord,
} from '@/api/masterdata';
import type { Item, ItemType } from '@/api/masterdata';
import { applyServerErrors, required } from '@/components/formHelpers';
import { PageHead } from '@/components/PageHead';
import { ErrorState, LoadingState } from '@/components/states';
import { CustomFieldInputs, customFieldBody } from './CustomFieldInputs';
import {
  BrandSelect,
  CategoryTreeSelect,
  ItemTypeSelect,
  ManufacturerSelect,
  UomSelect,
} from './selects';

/** Create or edit an item. The tracking mode and the base unit are read-only once the item has stock movements, with
 * the same explanation as the item page. The custom fields come from the definitions that apply to the item type. */
export default function ItemFormPage() {
  const { id } = useParams();
  const item = useRecord<Item>('items', id);
  const { t } = useTranslation('masterdata');
  if (id && item.isLoading) return <LoadingState />;
  if (id && (item.isError || !item.data))
    return (
      <ErrorState
        title={t('items.loadErrorTitle')}
        text={t('items.loadErrorText')}
        onRetry={() => void item.refetch()}
      />
    );
  return <ItemForm item={item.data} />;
}
export { ItemFormPage as Component };

function ItemForm({ item }: { item: Item | undefined }) {
  const { t } = useTranslation('masterdata');
  const navigate = useNavigate();
  const [form] = Form.useForm();
  const actions = useMasterActions('items');
  const types = useAllRows<ItemType>('item-types', '/api/v1/item-types/');
  const [problem, setProblem] = useState<string | null>(null);
  const itemType: string | undefined = Form.useWatch('item_type', form) ?? item?.item_type;
  const custom = useCustomFields('ITEM', itemType);
  const locked = Boolean(item?.has_movements);

  // A new item starts from its type's defaults; the person can change each of them.
  const applyTypeDefaults = (typeId: string) => {
    if (item) return;
    const type = types.data?.results.find((x) => x.id === typeId);
    if (!type) return;
    form.setFieldsValue({
      tracking_mode: type.default_tracking_mode,
      is_returnable: type.is_returnable_default,
      ...(type.default_uom ? { base_uom: type.default_uom } : {}),
      ...(type.default_category && !form.getFieldValue('category')
        ? { category: type.default_category }
        : {}),
    });
  };

  const submit = async (values: Record<string, unknown>) => {
    setProblem(null);
    const body: Record<string, unknown> = {
      name_en: values.name_en,
      name_bn: values.name_bn ?? '',
      description: values.description ?? '',
      category: values.category,
      item_type: values.item_type,
      brand: values.brand ?? null,
      manufacturer: values.manufacturer ?? null,
      base_uom: values.base_uom ?? undefined,
      purchase_uom: values.purchase_uom ?? undefined,
      issue_uom: values.issue_uom ?? undefined,
      tracking_mode: values.tracking_mode,
      is_returnable: values.is_returnable ?? false,
      shelf_life_days: values.shelf_life_days ?? null,
      standard_cost: values.standard_cost ?? null,
      legacy_code: values.legacy_code ?? '',
      hs_code: values.hs_code ?? '',
      custom_fields: customFieldBody(
        values.custom_fields as Record<string, unknown>,
        custom.fields,
      ),
    };
    try {
      if (item) {
        await actions.update.mutateAsync({ id: item.id, ...body });
        navigate(`/items/${item.id}`);
      } else {
        const created = await actions.create.mutateAsync({
          ...body,
          ...(values.sku ? { sku: values.sku } : {}),
        });
        navigate(`/items/${created.id}`);
      }
    } catch (error) {
      setProblem(applyServerErrors(form, error));
    }
  };

  return (
    <>
      <PageHead title={item ? t('items.edit') : t('items.new')} note={t('items.formNote')} />
      <div className="card">
        <Form
          form={form}
          layout="vertical"
          initialValues={item ?? { tracking_mode: 'BULK', is_returnable: false, custom_fields: {} }}
          onFinish={submit}
          onValuesChange={(changed) => {
            if (changed.item_type) applyTypeDefaults(changed.item_type as string);
          }}
        >
          <div className="form-grid">
            <Form.Item
              name="sku"
              label={t('items.sku')}
              extra={item ? t('items.skuFixed') : t('items.skuHint')}
            >
              <Input maxLength={40} disabled={Boolean(item)} className="mono" />
            </Form.Item>
            <Form.Item
              name="legacy_code"
              label={t('items.legacyCode')}
              extra={t('items.legacyHint')}
            >
              <Input maxLength={60} />
            </Form.Item>
            <Form.Item name="name_en" label={t('nameEn')} rules={[required(t)]}>
              <Input maxLength={200} />
            </Form.Item>
            <Form.Item name="name_bn" label={t('nameBn')}>
              <Input maxLength={200} lang="bn" />
            </Form.Item>
            <Form.Item name="item_type" label={t('items.itemType')} rules={[required(t)]}>
              <ItemTypeSelect allowClear={false} />
            </Form.Item>
            <Form.Item name="category" label={t('items.category')} rules={[required(t)]}>
              <CategoryTreeSelect allowClear={false} />
            </Form.Item>
            <Form.Item name="brand" label={t('items.brand')}>
              <BrandSelect />
            </Form.Item>
            <Form.Item name="manufacturer" label={t('items.manufacturer')}>
              <ManufacturerSelect />
            </Form.Item>
          </div>
          <Form.Item name="description" label={t('items.description')}>
            <Input.TextArea rows={2} />
          </Form.Item>

          <h2 className="section-title">{t('items.unitsSection')}</h2>
          {locked && (
            <Alert
              type="info"
              showIcon
              title={t('items.lockedNote')}
              style={{ marginBottom: 12 }}
            />
          )}
          <div className="form-grid">
            <Form.Item
              name="tracking_mode"
              label={t('tracking')}
              extra={locked ? t('items.lockedHint') : t('items.trackingHint')}
            >
              <Select
                disabled={locked}
                options={TRACKING_MODES.map((m) => ({ value: m, label: t(`trackingModes.${m}`) }))}
              />
            </Form.Item>
            <Form.Item
              name="base_uom"
              label={t('items.baseUom')}
              extra={locked ? t('items.lockedHint') : t('items.baseHint')}
            >
              <UomSelect allowClear={false} disabled={locked} />
            </Form.Item>
            <Form.Item
              name="purchase_uom"
              label={t('items.purchaseUom')}
              extra={t('items.unitHint')}
            >
              <UomSelect />
            </Form.Item>
            <Form.Item name="issue_uom" label={t('items.issueUom')} extra={t('items.unitHint')}>
              <UomSelect />
            </Form.Item>
            <Form.Item name="is_returnable" label={t('returnable')} valuePropName="checked">
              <Switch />
            </Form.Item>
            <Form.Item name="shelf_life_days" label={t('items.shelfLife')}>
              <InputNumber min={1} precision={0} style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item
              name="standard_cost"
              label={t('items.standardCost')}
              extra={t('items.costHint')}
            >
              <InputNumber min="0" stringMode step="0.01" style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item name="hs_code" label={t('items.hsCode')}>
              <Input maxLength={20} />
            </Form.Item>
          </div>

          {custom.fields.length > 0 && (
            <>
              <h2 className="section-title">{t('items.customFields')}</h2>
              <div className="form-grid">
                <CustomFieldInputs fields={custom.fields} />
              </div>
            </>
          )}
          {problem && <Alert type="error" showIcon title={problem} style={{ marginBottom: 12 }} />}
          <Space wrap>
            <Button
              type="primary"
              htmlType="submit"
              loading={actions.create.isPending || actions.update.isPending}
            >
              {t('save', { ns: 'common' })}
            </Button>
            <Button onClick={() => navigate(item ? `/items/${item.id}` : '/items')}>
              {t('cancel', { ns: 'common' })}
            </Button>
          </Space>
        </Form>
      </div>
    </>
  );
}
