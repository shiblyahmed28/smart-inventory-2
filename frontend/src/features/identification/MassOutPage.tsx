import { App, Button, Form } from 'antd';
import { useTranslation } from 'react-i18next';
import { useNavigate, useParams } from 'react-router';
import { errorText } from '@/api/errors';
import { useSessionActions } from '@/api/sessions';
import { PartyPicker } from '@/components/PartyPicker';
import type { ScanMethod, ScanOutcome } from '@/components/scan/ScanInput';
import { WarehousePicker } from '@/components/WarehousePicker';
import { MassHead, SessionScreen, SessionStart } from './MassSession';

/** Scan many units, look at the counters, issue them to one receiver (CONCEPT §48). */
export default function MassOutPage() {
  const { t } = useTranslation('identification');
  const { message } = App.useApp();
  const { id } = useParams();
  const navigate = useNavigate();
  const actions = useSessionActions('OUT');
  const fail = (error: unknown) => void message.error(errorText(error));

  const scan = async (value: string, method: ScanMethod): Promise<ScanOutcome> => {
    try {
      const answer = await actions.scan(id as string, { value, method });
      const row = answer.session.lines.find((r) => r.id === answer.line);
      if (answer.duplicate) return { ok: false, text: t('mass.listed', { value }) };
      return {
        ok: row?.result === 'VALID',
        text: `${value}: ${t(`mass.result.${row?.result ?? 'NOT_FOUND'}`, { note: row?.note })}`,
      };
    } catch (error) {
      return { ok: false, text: errorText(error) };
    }
  };

  return (
    <>
      <MassHead direction="OUT" />
      {id ? (
        <SessionScreen
          key={id}
          direction="OUT"
          id={id}
          onScan={scan}
          blocked={(s) => (s.counterparty ? null : t('mass.chooseReceiver'))}
          head={(s) => (
            <PartyPicker
              placeholder={t('mass.receiver')}
              value={s.counterparty}
              onChange={(counterparty) =>
                actions.change.mutate({ id: s.id, counterparty }, { onError: fail })
              }
            />
          )}
        />
      ) : (
        <SessionStart
          direction="OUT"
          form={
            <Form<{ warehouse: string; counterparty?: string }>
              layout="vertical"
              className="phone-section"
              onFinish={(body) =>
                actions.start.mutate(body, {
                  onSuccess: (s) => void navigate(`/scan/out/${s.id}`),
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
              <Form.Item name="counterparty" label={t('mass.receiver')}>
                <PartyPicker />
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
    </>
  );
}
export { MassOutPage as Component };
