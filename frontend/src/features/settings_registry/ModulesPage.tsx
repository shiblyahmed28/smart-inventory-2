import { Button, Switch } from 'antd';
import { useTranslation } from 'react-i18next';
import { useChangeFeatureFlag, useFeatureFlags } from '@/api/settings';
import { useCan } from '@/auth/useCan';
import { PageHead } from '@/components/PageHead';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';

/** Which optional modules are on for this organization. */
export default function ModulesPage() {
  const { t, i18n } = useTranslation('settings');
  const flags = useFeatureFlags();
  const change = useChangeFeatureFlag();
  const can = useCan();
  const editable = can('settings.config.manage');

  let body;
  if (flags.isLoading) body = <LoadingState />;
  else if (flags.isError || !flags.data)
    body = <ErrorState title={t('modules.errorTitle')} onRetry={() => void flags.refetch()} />;
  else if (flags.data.length === 0) body = <EmptyState title={t('modules.empty')} />;
  else
    body = (
      <div className="card">
        {flags.data.map((flag) => {
          const name = i18n.language === 'bn' ? flag.name_bn : flag.name_en;
          return (
            <div className="setting" key={flag.key} data-testid={`module-${flag.key}`}>
              <div>
                <b>{name}</b>
                <div className="setting-source">
                  {t(`general.setAt.${flag.source}`, { defaultValue: flag.source })}
                </div>
              </div>
              <div className="setting-input setting-input-row">
                <Switch
                  aria-label={name}
                  checked={flag.enabled}
                  disabled={!editable || change.isPending}
                  onChange={(enabled) => change.mutate({ key: flag.key, enabled })}
                />
                {editable && flag.source === 'ORGANIZATION' && (
                  <Button
                    size="small"
                    onClick={() => change.mutate({ key: flag.key, enabled: null })}
                  >
                    {t('general.reset')}
                  </Button>
                )}
              </div>
            </div>
          );
        })}
      </div>
    );

  return (
    <>
      <PageHead title={t('modules.title')} note={t('modules.note')} />
      {body}
    </>
  );
}
export { ModulesPage as Component };
