import { Alert, Button, Form, Input, InputNumber, Select, Switch } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { errorText } from '@/api/errors';
import { useEmailConfig, useEmailConfigActions } from '@/api/notifications';
import type { EmailConfig, EmailConfigInput } from '@/api/notifications';
import { applyServerErrors, emailRule, required } from '@/components/formHelpers';
import { PageHead } from '@/components/PageHead';
import { ErrorState, LoadingState } from '@/components/states';

/** The organization's SMTP server (write-only password) and the "send a test" action. */
export default function EmailSettingsPage() {
  const { t } = useTranslation('notifications');
  const config = useEmailConfig();

  let body;
  if (config.isLoading) body = <LoadingState />;
  else if (config.isError || !config.data)
    body = <ErrorState title={t('email.errorTitle')} onRetry={() => void config.refetch()} />;
  else
    body = (
      <div className="stack">
        <div className="card">
          <TestEmail />
        </div>
        <div className="card">
          <ConfigForm config={config.data} />
        </div>
      </div>
    );
  return (
    <>
      <PageHead title={t('email.title')} note={t('email.note')} />
      {body}
    </>
  );
}
export { EmailSettingsPage as Component };

function TestEmail() {
  const { t } = useTranslation('notifications');
  const { test } = useEmailConfigActions();
  const [to, setTo] = useState('');
  return (
    <section aria-label={t('email.testTitle')}>
      <div className="card-head">
        <h2>{t('email.testTitle')}</h2>
      </div>
      <div className="filter-bar">
        <Input
          type="email"
          value={to}
          onChange={(e) => setTo(e.target.value)}
          placeholder={t('email.testTo')}
          aria-label={t('email.testTo')}
          style={{ maxWidth: 320 }}
        />
        <Button type="primary" loading={test.isPending} onClick={() => test.mutate(to.trim())}>
          {t('email.sendTest')}
        </Button>
      </div>
      <p className="muted">{t('email.testHint')}</p>
      {test.isSuccess &&
        (test.data.sent ? (
          <Alert type="success" showIcon title={t('email.testSent')} />
        ) : (
          <Alert
            type="error"
            showIcon
            title={t('email.testFailed')}
            description={t(`email.reason.${test.data.error}`, { defaultValue: test.data.error })}
          />
        ))}
      {test.isError && <Alert type="error" showIcon title={errorText(test.error)} />}
    </section>
  );
}

function ConfigForm({ config }: { config: EmailConfig }) {
  const { t } = useTranslation('notifications');
  const { save } = useEmailConfigActions();
  const [form] = Form.useForm<EmailConfigInput>();
  const [problem, setProblem] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  return (
    <section aria-label={t('email.serverTitle')}>
      <div className="card-head">
        <h2>{t('email.serverTitle')}</h2>
      </div>
      {!config.configured && (
        <Alert type="info" showIcon title={t('email.usingDefault')} style={{ marginBottom: 12 }} />
      )}
      <Form
        form={form}
        layout="vertical"
        initialValues={{
          port: 587,
          security: 'TLS',
          timeout: 10,
          is_active: true,
          ...(config.configured ? config : {}),
          password: undefined,
        }}
        onFinish={async (values) => {
          setSaved(false);
          setProblem(null);
          const { password, ...rest } = values;
          try {
            // an untouched password field is left out, so the stored password stays
            await save.mutateAsync({ ...rest, ...(password ? { password } : {}) });
            form.setFieldValue('password', undefined);
            setSaved(true);
          } catch (error) {
            setProblem(applyServerErrors(form, error));
          }
        }}
      >
        <div className="form-grid">
          <Form.Item name="host" label={t('email.host')} rules={[required(t)]}>
            <Input maxLength={253} />
          </Form.Item>
          <Form.Item name="port" label={t('email.port')} rules={[{ required: true }]}>
            <InputNumber min={1} max={65535} precision={0} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="security" label={t('email.security')}>
            <Select
              options={['TLS', 'SSL', 'NONE'].map((value) => ({
                value,
                label: t(`email.securityIs.${value}`),
              }))}
            />
          </Form.Item>
          <Form.Item name="timeout" label={t('email.timeout')}>
            <InputNumber min={1} max={60} precision={0} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="username" label={t('email.username')}>
            <Input maxLength={254} autoComplete="off" />
          </Form.Item>
          <Form.Item name="password" label={t('email.password')}>
            <Input.Password
              maxLength={500}
              autoComplete="new-password"
              visibilityToggle={false}
              placeholder={config.has_password ? t('email.passwordSaved') : ''}
            />
          </Form.Item>
          <Form.Item
            name="from_email"
            label={t('email.fromEmail')}
            rules={[required(t), emailRule(t)]}
          >
            <Input />
          </Form.Item>
          <Form.Item name="from_name" label={t('email.fromName')}>
            <Input maxLength={200} />
          </Form.Item>
          <Form.Item name="reply_to" label={t('email.replyTo')} rules={[emailRule(t)]}>
            <Input />
          </Form.Item>
          <Form.Item name="admin_bcc" label={t('email.adminBcc')} rules={[emailRule(t)]}>
            <Input />
          </Form.Item>
          <Form.Item name="is_active" label={t('email.active')} valuePropName="checked">
            <Switch />
          </Form.Item>
        </div>
        {problem && <Alert type="error" showIcon title={problem} style={{ marginBottom: 12 }} />}
        {saved && (
          <Alert type="success" showIcon title={t('email.saved')} style={{ marginBottom: 12 }} />
        )}
        <Button type="primary" htmlType="submit" loading={save.isPending}>
          {t('save', { ns: 'common' })}
        </Button>
      </Form>
    </section>
  );
}
