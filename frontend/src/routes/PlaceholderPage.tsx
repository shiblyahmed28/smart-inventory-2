import { useTranslation } from 'react-i18next';
import { useLocation } from 'react-router';
import { EmptyState } from '@/components/states';
import { PageHead } from '@/components/PageHead';
import { NAV_ITEMS } from '@/layouts/nav';

/** Stand-in for every screen that a later sub-phase builds. */
export function Component() {
  const { t } = useTranslation();
  const { pathname } = useLocation();
  const item = NAV_ITEMS.find((n) => n.path === pathname);
  return (
    <>
      <PageHead title={item ? t(`menu:item.${item.labelKey}`) : t('placeholder.title')} />
      <div className="card">
        <EmptyState title={t('placeholder.title')} text={t('placeholder.text')} />
      </div>
    </>
  );
}
