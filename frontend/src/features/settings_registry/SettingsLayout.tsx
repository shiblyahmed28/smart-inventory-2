import { useTranslation } from 'react-i18next';
import { NavLink, Outlet } from 'react-router';
import { useCan } from '@/auth/useCan';

const SECTIONS = [
  { path: '/admin/settings', key: 'general', permission: 'settings.config.view' },
  { path: '/admin/settings/email', key: 'email', permission: 'settings.email.manage' },
  {
    path: '/admin/notifications/rules',
    key: 'notifications',
    permission: 'notifications.rule.manage',
  },
  { path: '/admin/settings/modules', key: 'modules', permission: 'settings.config.view' },
  { path: '/admin/settings/numbering', key: 'numbering', permission: 'settings.config.view' },
  { path: '/admin/settings/terminology', key: 'terminology', permission: 'settings.config.view' },
];

/** Master Settings frame from the mockup: sections on the left, the chosen section on the right. */
export default function SettingsLayout() {
  const { t } = useTranslation('settings');
  const can = useCan();
  return (
    <div className="settings-layout">
      <nav className="card settings-nav" aria-label={t('sections.label')}>
        {SECTIONS.filter((s) => can(s.permission)).map((s) => (
          <NavLink key={s.key} to={s.path} end>
            {t(`sections.${s.key}`)}
          </NavLink>
        ))}
      </nav>
      <div className="settings-body">
        <Outlet />
      </div>
    </div>
  );
}
export { SettingsLayout as Component };
