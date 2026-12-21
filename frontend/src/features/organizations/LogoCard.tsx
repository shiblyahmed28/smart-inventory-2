import { Alert, Button, Space } from 'antd';
import { useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { useLogoActions, useOrganizationLogo } from '@/api/branding';
import { ApiError, errorText } from '@/api/errors';
import { useCan } from '@/auth/useCan';

/** The logo shown at the top of the sidebar, with upload and remove for whoever manages the organization. */
export function LogoCard({ organizationId }: { organizationId: string }) {
  const { t } = useTranslation('organizations');
  const can = useCan();
  const logo = useOrganizationLogo();
  const actions = useLogoActions(organizationId);
  const input = useRef<HTMLInputElement>(null);
  const manages = can('orgs.organization.manage');
  const error = actions.choose.error;
  return (
    <section className="card" aria-label={t('logo.title')}>
      <div className="card-head">
        <h2>{t('logo.title')}</h2>
      </div>
      {logo ? (
        <img className="logo-preview" src={logo} alt={t('logo.alt')} />
      ) : (
        <p className="muted">{t('logo.none')}</p>
      )}
      {manages && (
        <Space wrap style={{ marginTop: 12 }}>
          <input
            ref={input}
            type="file"
            hidden
            accept="image/png,image/jpeg,image/webp"
            data-testid="logo-input"
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = '';
              if (file) actions.choose.mutate(file);
            }}
          />
          {can('files.attachment.upload') && (
            <Button loading={actions.choose.isPending} onClick={() => input.current?.click()}>
              {t('logo.choose')}
            </Button>
          )}
          {logo && (
            <Button loading={actions.remove.isPending} onClick={() => actions.remove.mutate()}>
              {t('logo.remove')}
            </Button>
          )}
        </Space>
      )}
      <p className="muted">{t('logo.hint')}</p>
      {error && (
        <Alert
          type="error"
          showIcon
          title={
            error instanceof ApiError && error.details[0]
              ? error.details[0].message
              : errorText(error)
          }
        />
      )}
    </section>
  );
}
