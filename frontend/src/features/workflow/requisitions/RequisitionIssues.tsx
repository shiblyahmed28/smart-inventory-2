import { formatDocNo } from '@/i18n/digits';
import { Button, Input, Modal, Select, Space, Tag } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { useAttachments } from '@/api/files';
import type { RequisitionDetail } from '@/api/requisitions';
import { useCan } from '@/auth/useCan';
import { formatDateTime } from '@/components/datetime';
import { typedCode } from './common';
import type { Act } from './common';

/** What has left the store, and the confirmation that it arrived. */
export function Issues({
  requisition,
  mine,
  store,
  unconfirmed,
  act,
  working,
}: {
  requisition: RequisitionDetail;
  mine: boolean;
  store: boolean;
  unconfirmed: boolean;
  act: Act;
  working: boolean;
}) {
  const { t, i18n } = useTranslation('workflow');
  const lang = i18n.language;
  const can = useCan();
  const [open, setOpen] = useState(false);
  const [code, setCode] = useState('');
  const [attachment, setAttachment] = useState<string>();
  const files = useAttachments(
    'workflow.requisition',
    requisition.id,
    open && can('files.attachment.view'),
  );

  return (
    <section className="card stack" aria-label={t('req.issues')}>
      <h3>{t('req.issues')}</h3>
      {requisition.issues.map((issue) => (
        <div key={issue.id}>
          <Link className="mono" to={`/stock/transactions/${issue.transaction}`}>
            {formatDocNo(issue.number)}
          </Link>{' '}
          · {formatDateTime(issue.issued_at, lang)} · {issue.issued_by_name}{' '}
          {issue.reversed_at ? (
            <Tag color="error">{t('req.reversed')}</Tag>
          ) : issue.confirmed_at ? (
            <Tag color="success">{t(`req.received.${issue.method || 'CODE'}`)}</Tag>
          ) : (
            <Tag color="warning">{t('req.notConfirmed')}</Tag>
          )}
        </div>
      ))}
      {unconfirmed && (
        <Space wrap>
          {mine && (
            <Button
              type="primary"
              loading={working}
              onClick={() => act({ step: 'handover', body: {} }, 'req.done.handover')}
            >
              {t('req.confirmMine')}
            </Button>
          )}
          {store && !mine && (
            <Button onClick={() => act({ step: 'handover-code' }, 'req.done.code')}>
              {t('req.sendCode')}
            </Button>
          )}
          {(store || mine) && <Button onClick={() => setOpen(true)}>{t('req.enterCode')}</Button>}
        </Space>
      )}
      <Modal
        open={open}
        title={t('req.enterCode')}
        okText={t('req.confirm')}
        cancelText={t('cancel', { ns: 'common' })}
        confirmLoading={working}
        okButtonProps={{
          disabled: !attachment && code.length !== 6,
        }}
        onCancel={() => setOpen(false)}
        onOk={() => {
          act(
            { step: 'handover', body: attachment ? { attachment } : { code } },
            'req.done.handover',
          );
          setOpen(false);
          setCode('');
          setAttachment(undefined);
        }}
      >
        <label htmlFor="handover-code">{t('req.code')}</label>
        <Input
          id="handover-code"
          inputMode="numeric"
          autoComplete="one-time-code"
          maxLength={6}
          value={code}
          onChange={(e) => setCode(typedCode(e.target.value))}
        />
        {files.data && files.data.results.length > 0 && (
          <Select
            aria-label={t('req.orFile')}
            placeholder={t('req.orFile')}
            allowClear
            style={{ width: '100%', marginTop: 12 }}
            value={attachment}
            onChange={setAttachment}
            options={files.data.results.map((f) => ({ value: f.id, label: f.original_name }))}
          />
        )}
      </Modal>
    </section>
  );
}
