import { Alert, Button, Form, Input, InputNumber, Select } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useMe } from '@/api/me';
import { useOrganization, useUpdateOrganization } from '@/api/organizations';
import { useCan } from '@/auth/useCan';
import { AttachmentList } from '@/components/AttachmentList';
import { AuditTrail } from '@/components/AuditTrail';
import { LogoCard } from './LogoCard';
import { applyServerErrors, hexRule, contrastRule, required } from '@/components/formHelpers';
import { useTheme } from '@/theme/ThemeProvider';
import { PageHead } from '@/components/PageHead';
import { ErrorState, LoadingState } from '@/components/states';
import { localizeDigits } from '@/i18n/digits';
import { contrastRatio, isAcceptableBrand, normalizeHex } from '@/theme/contrast';

/** Organization profile and branding. Everyone in the organization reads it; `orgs.organization.manage` edits it. */
export default function OrganizationPage() {
  const { tokens } = useTheme();
  const { t, i18n } = useTranslation('organizations');
  const me = useMe();
  const orgId =
    me.data?.permissions_organization ??
    me.data?.organizations.find((o) => o.is_default)?.id ??
    null;
  const organization = useOrganization(orgId);
  const update = useUpdateOrganization(orgId ?? '');
  const can = useCan();
  const canEdit = can('orgs.organization.manage');
  const [form] = Form.useForm();
  const [saved, setSaved] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const brand = Form.useWatch('brand_color', form) as string | undefined;

  const hex = normalizeHex(brand ?? '');
  const ratio = hex ? contrastRatio(hex) : 0;
  const ratioText = localizeDigits(ratio.toFixed(2), i18n.language);

  let body;
  if (organization.isLoading || me.isLoading) body = <LoadingState />;
  else if (organization.isError || !organization.data)
    body = (
      <ErrorState
        title={t('errorTitle')}
        text={t('errorText')}
        onRetry={() => void organization.refetch()}
      />
    );
  else
    body = (
      <Form
        form={form}
        layout="vertical"
        disabled={!canEdit}
        initialValues={organization.data}
        key={organization.data.id}
        onFinish={async (values) => {
          setSaved(false);
          setProblem(null);
          try {
            await update.mutateAsync({ ...values, brand_color: values.brand_color ?? '' });
            setSaved(true);
          } catch (error) {
            setProblem(applyServerErrors(form, error));
          }
        }}
      >
        <div className="form-grid">
          <Form.Item label={t('code')}>
            <Input value={organization.data.code} disabled aria-label={t('code')} />
          </Form.Item>
          <Form.Item name="name_en" label={t('nameEn')} rules={[required(t)]}>
            <Input maxLength={200} />
          </Form.Item>
          <Form.Item name="name_bn" label={t('nameBn')}>
            <Input maxLength={200} lang="bn" />
          </Form.Item>
          <Form.Item name="legal_name" label={t('legalName')}>
            <Input maxLength={200} />
          </Form.Item>
          <Form.Item name="default_language" label={t('defaultLanguage')}>
            <Select
              options={[
                { value: 'en', label: 'English' },
                { value: 'bn', label: 'বাংলা' },
              ]}
            />
          </Form.Item>
          <Form.Item name="base_currency" label={t('currency')}>
            <Input maxLength={3} />
          </Form.Item>
          <Form.Item name="fiscal_year_start_month" label={t('fiscalStart')}>
            <InputNumber min={1} max={12} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="timezone" label={t('timezone')}>
            <Input />
          </Form.Item>
        </div>
        <h2 className="section-title">{t('branding')}</h2>
        <div className="form-grid">
          <Form.Item
            name="brand_color"
            label={t('brandColor')}
            rules={[hexRule(t), contrastRule(t)]}
            extra={
              <span
                role="status"
                className={hex && !isAcceptableBrand(hex) ? 'danger-text' : 'muted'}
              >
                {hex ? t('contrast', { ratio: ratioText }) : t('brandHint')}
              </span>
            }
          >
            <Input
              maxLength={7}
              placeholder={tokens.primary}
              addonBefore={
                <input
                  type="color"
                  aria-label={t('brandColor')}
                  value={(hex ?? tokens.primary).toLowerCase()}
                  disabled={!canEdit}
                  onChange={(e) => form.setFieldValue('brand_color', e.target.value.toUpperCase())}
                />
              }
            />
          </Form.Item>
        </div>
        {saved && <Alert type="success" showIcon title={t('saved')} style={{ marginBottom: 12 }} />}
        {problem && <Alert type="error" showIcon title={problem} style={{ marginBottom: 12 }} />}
        {canEdit ? (
          <Button type="primary" htmlType="submit" loading={update.isPending}>
            {t('save', { ns: 'common' })}
          </Button>
        ) : (
          <div className="muted">{t('readOnly')}</div>
        )}
      </Form>
    );

  return (
    <>
      <PageHead title={t('title')} note={t('note')} />
      <div className="stack">
        <div className="card">{body}</div>
        {organization.data && (
          <>
            <LogoCard organizationId={organization.data.id} />
            <div className="card">
              <AttachmentList
                ownerType="organizations.organization"
                ownerId={organization.data.id}
              />
            </div>
            <div className="card">
              <AuditTrail objectType="organizations.organization" objectId={organization.data.id} />
            </div>
          </>
        )}
      </div>
    </>
  );
}
export { OrganizationPage as Component };
