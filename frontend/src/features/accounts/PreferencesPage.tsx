import { Alert, Button, Form, Input, Radio } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useQueryClient } from '@tanstack/react-query';
import { updatePreferences } from '@/api/accounts';
import { useMe } from '@/api/me';
import type { Me } from '@/api/me';
import { useActiveOrganizationId } from '@/api/organization';
import { applyServerErrors, contrastRule, hexRule } from '@/components/formHelpers';
import { PageHead } from '@/components/PageHead';
import { ErrorState, LoadingState } from '@/components/states';
import { localizeDigits } from '@/i18n/digits';
import { setLanguage } from '@/i18n';
import { applyDensity } from '@/prefs/density';
import { contrastRatio, normalizeHex } from '@/theme/contrast';
import { useTheme } from '@/theme/ThemeProvider';
import { THEME_IDS } from '@/theme/tokens';

/** Theme, colour, language and density, saved to the server so they follow the user to another browser. */
export default function PreferencesPage() {
  const { tokens } = useTheme();
  const { t, i18n } = useTranslation('accounts');
  const me = useMe();
  const org = useActiveOrganizationId();
  const client = useQueryClient();
  const { setThemeId, setBrand } = useTheme();
  const [form] = Form.useForm();
  const [saved, setSaved] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const colour = Form.useWatch('primary_color', form) as string | undefined;

  if (me.isLoading) return <LoadingState />;
  if (me.isError || !me.data)
    return (
      <ErrorState
        title={t('profile.errorTitle')}
        text={t('profile.errorText')}
        onRetry={() => void me.refetch()}
      />
    );

  const hex = normalizeHex(colour ?? '');
  const ratioText = localizeDigits(contrastRatio(hex ?? '').toFixed(2), i18n.language);

  return (
    <>
      <PageHead title={t('prefs.title')} note={t('prefs.note')} />
      <div className="card">
        <Form
          form={form}
          layout="vertical"
          initialValues={me.data.preferences}
          onFinish={async (values) => {
            setSaved(false);
            setProblem(null);
            setBusy(true);
            try {
              const prefs = await updatePreferences({
                theme: values.theme,
                language: values.language,
                primary_color: hex ?? '',
                density: values.density,
              });
              client.setQueryData<Me>(['me', org], (old) =>
                old ? { ...old, preferences: prefs } : old,
              );
              setThemeId(prefs.theme);
              setBrand(prefs.primary_color || null);
              setLanguage(prefs.language);
              applyDensity(prefs.density);
              setSaved(true);
            } catch (error) {
              setProblem(applyServerErrors(form, error));
            } finally {
              setBusy(false);
            }
          }}
        >
          <Form.Item name="theme" label={t('prefs.theme')}>
            <Radio.Group
              options={THEME_IDS.map((id) => ({
                value: id,
                label: t(`theme.${id}`, { ns: 'common' }),
              }))}
            />
          </Form.Item>
          <Form.Item name="language" label={t('prefs.language')}>
            <Radio.Group
              options={[
                { value: 'en', label: 'English' },
                { value: 'bn', label: 'বাংলা' },
              ]}
            />
          </Form.Item>
          <Form.Item name="density" label={t('prefs.density')}>
            <Radio.Group
              options={[
                { value: 'comfortable', label: t('prefs.comfortable') },
                { value: 'compact', label: t('prefs.compact') },
              ]}
            />
          </Form.Item>
          <Form.Item
            name="primary_color"
            label={t('prefs.primary')}
            rules={[hexRule(t), contrastRule(t)]}
            extra={
              <span role="status" className="muted">
                {hex ? t('prefs.contrast', { ratio: ratioText }) : t('prefs.primaryHint')}
              </span>
            }
          >
            <Input
              maxLength={7}
              placeholder={tokens.primary}
              allowClear
              addonBefore={
                <input
                  type="color"
                  aria-label={t('prefs.primary')}
                  value={(hex ?? tokens.primary).toLowerCase()}
                  onChange={(e) =>
                    form.setFieldValue('primary_color', e.target.value.toUpperCase())
                  }
                />
              }
            />
          </Form.Item>
          {saved && (
            <Alert type="success" showIcon title={t('prefs.saved')} style={{ marginBottom: 12 }} />
          )}
          {problem && <Alert type="error" showIcon title={problem} style={{ marginBottom: 12 }} />}
          <Button type="primary" htmlType="submit" loading={busy}>
            {t('save', { ns: 'common' })}
          </Button>
        </Form>
      </div>
    </>
  );
}
export { PreferencesPage as Component };
