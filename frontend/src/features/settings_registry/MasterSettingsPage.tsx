import { Alert, Button, Input, InputNumber, Segmented, Select, Switch } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { errorText } from '@/api/errors';
import { ApiError } from '@/api/errors';
import { useMe } from '@/api/me';
import { useChangeSetting, useSettings } from '@/api/settings';
import type { Setting, SettingLevel } from '@/api/settings';
import { useCan } from '@/auth/useCan';
import { PageHead } from '@/components/PageHead';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';

/** Every setting, grouped by module, with its effective value and where that value comes from. */
export default function MasterSettingsPage() {
  const { t } = useTranslation('settings');
  const settings = useSettings();
  const me = useMe();
  const [level, setLevel] = useState<SettingLevel>('ORGANIZATION');

  let body;
  if (settings.isLoading) body = <LoadingState />;
  else if (settings.isError || !settings.data)
    body = (
      <ErrorState
        title={t('general.errorTitle')}
        text={t('general.errorText')}
        onRetry={() => void settings.refetch()}
      />
    );
  else if (settings.data.length === 0) body = <EmptyState title={t('general.empty')} />;
  else {
    const modules = [...new Set(settings.data.map((s) => s.module))];
    body = (
      <div className="stack">
        {modules.map((module) => (
          <div className="card" key={module}>
            <div className="card-head">
              <h2>{t(`module.${module}`, { defaultValue: module })}</h2>
            </div>
            {settings.data
              .filter((s) => s.module === module)
              .map((s) => (
                // the key holds the stored value, so a row re-reads it after a save or a reset
                <SettingRow
                  key={`${s.key}:${s.source}:${JSON.stringify(s.value)}`}
                  setting={s}
                  level={level}
                />
              ))}
          </div>
        ))}
      </div>
    );
  }

  return (
    <>
      <PageHead
        title={t('general.title')}
        note={t('general.note')}
        actions={
          me.data?.is_super_admin ? (
            <Segmented<SettingLevel>
              aria-label={t('general.level')}
              value={level}
              onChange={setLevel}
              options={[
                { value: 'ORGANIZATION', label: t('source.ORGANIZATION') },
                { value: 'SYSTEM', label: t('source.SYSTEM') },
              ]}
            />
          ) : undefined
        }
      />
      {body}
    </>
  );
}
export { MasterSettingsPage as Component };

function SettingRow({ setting, level }: { setting: Setting; level: SettingLevel }) {
  const { t, i18n } = useTranslation('settings');
  const can = useCan();
  const change = useChangeSetting();
  const [draft, setDraft] = useState<unknown>(setting.is_secret ? '' : setting.value);
  const [problem, setProblem] = useState<string | null>(null);
  const bn = i18n.language === 'bn';
  const name = bn ? setting.name_bn : setting.name_en;
  const help = bn ? setting.help_bn : setting.help_en;
  const editable = can('settings.config.manage') && setting.levels.includes(level);
  const dirty = setting.is_secret
    ? draft !== ''
    : JSON.stringify(draft) !== JSON.stringify(setting.value);

  const save = (value: unknown) => {
    setProblem(null);
    change.mutate(
      { key: setting.key, level, value },
      {
        onError: (error) =>
          setProblem(
            error instanceof ApiError && error.details[0]
              ? error.details[0].message
              : errorText(error),
          ),
      },
    );
  };

  const common = { disabled: !editable, 'aria-label': name, style: { width: '100%' } };
  let input;
  if (setting.is_secret)
    input = (
      <Input.Password
        {...common}
        autoComplete="new-password"
        visibilityToggle={false}
        placeholder={setting.has_value ? t('general.secretSaved') : t('general.secretEmpty')}
        value={String(draft ?? '')}
        onChange={(e) => setDraft(e.target.value)}
      />
    );
  else if (setting.type === 'bool')
    input = (
      <div>
        <Switch
          disabled={!editable}
          aria-label={name}
          checked={Boolean(draft)}
          onChange={setDraft}
        />
      </div>
    );
  else if (setting.type === 'int')
    input = (
      <InputNumber
        {...common}
        min={setting.minimum ?? undefined}
        max={setting.maximum ?? undefined}
        precision={0}
        value={draft as number | null}
        onChange={setDraft}
      />
    );
  else if (setting.type === 'choice' || setting.type === 'multi_choice')
    input = (
      <Select
        {...common}
        mode={setting.type === 'multi_choice' ? 'multiple' : undefined}
        value={draft as string | string[]}
        onChange={setDraft}
        options={setting.choices.map((value) => ({ value, label: value }))}
      />
    );
  else
    input = (
      <Input.TextArea
        {...common}
        autoSize
        maxLength={2000}
        value={String(draft ?? '')}
        onChange={(e) => setDraft(e.target.value)}
      />
    );

  return (
    <div className="setting" data-testid={`setting-${setting.key}`}>
      <div>
        <b>{name}</b>
        {help && <div className="muted">{help}</div>}
        <div className="muted mono">{setting.key}</div>
        <div className="setting-source" data-testid="setting-source">
          {t(`general.setAt.${setting.source}`, { defaultValue: setting.source })}
        </div>
      </div>
      <div className="setting-input">
        {input}
        {editable && (dirty || setting.source === level) && (
          <div className="setting-actions">
            {dirty && (
              <Button
                size="small"
                type="primary"
                loading={change.isPending}
                onClick={() => save(draft)}
              >
                {t('save', { ns: 'common' })}
              </Button>
            )}
            {setting.source === level && (
              <Button size="small" loading={change.isPending} onClick={() => save(null)}>
                {t('general.reset')}
              </Button>
            )}
          </div>
        )}
        {problem && <Alert type="error" showIcon title={problem} />}
      </div>
    </div>
  );
}
