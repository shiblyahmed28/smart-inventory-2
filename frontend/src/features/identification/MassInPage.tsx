import { App, Button, Collapse, Form, Input, InputNumber, Modal } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate, useParams } from 'react-router';
import { errorText } from '@/api/errors';
import { useSession, useSessionActions } from '@/api/sessions';
import type { RowFields, ScanRow } from '@/api/sessions';
import { ItemPicker } from '@/components/ItemPicker';
import { LocationTreeSelect } from '@/components/LocationTreeSelect';
import type { ScanMethod, ScanOutcome } from '@/components/scan/ScanInput';
import { SupplierPicker } from '@/components/SupplierPicker';
import { WarehousePicker } from '@/components/WarehousePicker';
import { MassHead, SessionScreen, SessionStart } from './MassSession';

/** Receive many at once (CONCEPT §45): the first row's item, place, lot and cost carry to the rows after it. */
export default function MassInPage() {
  const { t } = useTranslation('identification');
  const { message } = App.useApp();
  const { id } = useParams();
  const navigate = useNavigate();
  const actions = useSessionActions('IN');
  const session = useSession('IN', id);
  const [editing, setEditing] = useState<ScanRow | null>(null);
  const [form] = Form.useForm<RowFields & { count?: number }>();
  const fail = (error: unknown) => void message.error(errorText(error));
  const warehouse = session.data?.warehouse;

  const scan = async (value: string, method: ScanMethod): Promise<ScanOutcome> => {
    try {
      // what is filled in by hand goes with the next scan: the item first, then only serials
      const { item, location, lot_no, unit_cost } = form.getFieldsValue();
      const answer = await actions.scan(id as string, {
        value,
        method,
        ...filled({ item, location, lot_no, unit_cost }),
      });
      const row = answer.session.lines.find((r) => r.id === answer.line);
      if (answer.duplicate) return { ok: false, text: t('mass.listed', { value }) };
      form.resetFields();
      const ok = row?.result === 'VALID';
      const why = row?.reason ? t(`mass.reason.${row.reason}`) : t('mass.result.VALID');
      return { ok, text: `${value}: ${why}` };
    } catch (error) {
      return { ok: false, text: errorText(error) };
    }
  };

  const addByHand = async (values: RowFields & { count?: number }) => {
    try {
      await actions.scan(id as string, filled(values));
      form.resetFields();
    } catch (error) {
      fail(error);
    }
  };

  const byHand = () => (
    <Collapse
      ghost
      items={[
        {
          key: 'hand',
          label: t('mass.manual'),
          forceRender: true,
          children: (
            <Form form={form} layout="vertical" onFinish={(v) => void addByHand(v)}>
              <Form.Item name="item" label={t('mass.item')}>
                <ItemPicker placeholder={t('mass.fromFirst')} />
              </Form.Item>
              <RowInputs warehouse={warehouse} />
              <Form.Item name="count" label={t('mass.count')}>
                <InputNumber min={1} max={500} precision={0} style={{ width: '100%' }} />
              </Form.Item>
              <Button htmlType="submit" block>
                {t('mass.add')}
              </Button>
            </Form>
          ),
        },
      ]}
    />
  );

  return (
    <>
      <MassHead direction="IN" />
      {id ? (
        <SessionScreen
          key={id}
          direction="IN"
          id={id}
          onScan={scan}
          onEdit={setEditing}
          extra={byHand}
          head={(s) => (
            <SupplierPicker
              placeholder={t('mass.supplier')}
              value={s.supplier}
              onChange={(supplier) =>
                actions.change.mutate({ id: s.id, supplier }, { onError: fail })
              }
            />
          )}
        />
      ) : (
        <SessionStart
          direction="IN"
          form={
            <Form<{ warehouse: string; supplier?: string }>
              layout="vertical"
              className="phone-section"
              onFinish={(body) =>
                actions.start.mutate(body, {
                  onSuccess: (s) => void navigate(`/scan/in/${s.id}`),
                  onError: fail,
                })
              }
            >
              <Form.Item
                name="warehouse"
                label={t('mass.warehouse')}
                rules={[{ required: true, message: t('mass.choose') }]}
              >
                <WarehousePicker />
              </Form.Item>
              <Form.Item name="supplier" label={t('mass.supplier')}>
                <SupplierPicker />
              </Form.Item>
              <Button
                type="primary"
                htmlType="submit"
                block
                size="large"
                loading={actions.start.isPending}
              >
                {t('mass.start')}
              </Button>
            </Form>
          }
        />
      )}
      {editing && (
        <RowEditor
          row={editing}
          warehouse={warehouse}
          onClose={() => setEditing(null)}
          onSave={(body) =>
            actions.changeRow.mutate(
              { id: id as string, line: editing.id, body },
              { onSuccess: () => setEditing(null), onError: fail },
            )
          }
        />
      )}
    </>
  );
}
export { MassInPage as Component };

/** What was filled in; a blank field is left to the first row. */
function filled<T extends object>(values: T): Partial<T> {
  return Object.fromEntries(
    Object.entries(values).filter(([, v]) => v !== undefined && v !== null && v !== ''),
  ) as Partial<T>;
}

function RowInputs({ warehouse }: { warehouse: string | undefined }) {
  const { t } = useTranslation('identification');
  return (
    <>
      <Form.Item name="location" label={t('mass.location')}>
        <LocationTreeSelect warehouse={warehouse} placeholder={t('mass.fromFirst')} />
      </Form.Item>
      <Form.Item name="lot_no" label={t('mass.lot')}>
        <Input placeholder={t('mass.fromFirst')} maxLength={60} />
      </Form.Item>
      <Form.Item name="unit_cost" label={t('mass.cost')}>
        <InputNumber<string> stringMode min="0" precision={6} style={{ width: '100%' }} />
      </Form.Item>
      <Form.Item name="qty" label={t('mass.qty')}>
        <InputNumber<string> stringMode min="0" precision={6} style={{ width: '100%' }} />
      </Form.Item>
      <Form.Item name="serial_no" label={t('mass.serial')}>
        <Input maxLength={100} />
      </Form.Item>
    </>
  );
}

function RowEditor({
  row,
  warehouse,
  onSave,
  onClose,
}: {
  row: ScanRow;
  warehouse: string | undefined;
  onSave: (body: RowFields) => void;
  onClose: () => void;
}) {
  const { t } = useTranslation('identification');
  const [form] = Form.useForm<RowFields>();
  return (
    <Modal
      open
      title={t('mass.row', { number: row.row_no })}
      okText={t('mass.save')}
      cancelText={t('mass.cancel')}
      onCancel={onClose}
      onOk={() => {
        // an emptied field goes back to the first row's value
        const v = form.getFieldsValue();
        onSave({
          location: v.location ?? null,
          lot_no: v.lot_no ?? '',
          unit_cost: v.unit_cost || null,
          qty: v.qty || null,
          serial_no: v.serial_no ?? '',
        });
      }}
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={{
          location: row.location ?? undefined,
          lot_no: row.lot_no,
          unit_cost: row.unit_cost ?? undefined,
          qty: row.qty ?? undefined,
          serial_no: row.serial_no,
        }}
      >
        <RowInputs warehouse={warehouse} />
      </Form>
    </Modal>
  );
}
