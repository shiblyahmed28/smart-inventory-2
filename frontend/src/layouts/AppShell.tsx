import { GlobalSearch } from './GlobalSearch';
import { App as AntApp, Dropdown } from 'antd';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { NavLink, Outlet, useNavigate } from 'react-router';
import { errorText } from '@/api/errors';
import { useMe } from '@/api/me';
import { useDimensions } from '@/api/pools';
import { setErrorNotifier } from '@/api/queryClient';
import { useAuth } from '@/auth/AuthProvider';
import { useCan } from '@/auth/useCan';
import { useOrganizationLogo } from '@/api/branding';
import { NotificationBell } from '@/features/notifications/NotificationBell';
import { TerminologyOverlay } from '@/features/settings_registry/TerminologyOverlay';
import { Icon } from './icons';
import { LanguageToggle } from './LanguageToggle';
import { NAV } from './nav';
import { OrgSwitcher } from './OrgSwitcher';
import { PreferencesSync } from './PreferencesSync';
import { ThemeSwitcher } from './ThemeSwitcher';
import './shell.css';
import './features.css';
import { useDisplaySettings } from './useDisplaySettings';

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return (
    (parts[0]?.[0] ?? '') + (parts.length > 1 ? (parts.at(-1)?.[0] ?? '') : '')
  ).toUpperCase();
}

/** Sidebar + header + content, same structure as docs/mockup/theme.html. */
export function AppShell() {
  const { t } = useTranslation();
  const { notification } = AntApp.useApp();
  const { signOut, user } = useAuth();
  const me = useMe();
  const can = useCan();
  const dims = useDimensions();
  const hasDimensions = dims.showPool || dims.showGrade;
  const navigate = useNavigate();
  const [navOpen, setNavOpen] = useState(false);
  const displayKey = useDisplaySettings();
  const logo = useOrganizationLogo();

  useEffect(() => {
    setErrorNotifier((error) =>
      notification.error({ message: t('errors:title'), description: errorText(error) }),
    );
  }, [notification, t]);

  const name =
    me.data?.display_name || me.data?.username || (user?.profile.name as string | undefined) || '';

  return (
    <div className={`shell${navOpen ? ' nav-open' : ''}`}>
      <PreferencesSync />
      <TerminologyOverlay />
      <a className="skip-link" href="#content">
        {t('shell.skipToContent')}
      </a>
      <aside className="sidebar" aria-label={t('shell.mainNavigation')}>
        <div className="brand">
          {logo ? (
            <img className="logo logo-image" src={logo} alt="" data-testid="shell-logo" />
          ) : (
            <div className="logo">{t('logoMark')}</div>
          )}
          <div>
            <span>{t('app')}</span>
          </div>
        </div>
        <nav className="nav">
          {NAV.map((group) => ({
            ...group,
            items: group.items.filter(
              (i) =>
                (!i.anyOf || i.anyOf.some((code) => can(code))) && (!i.dimensions || hasDimensions),
            ),
          }))
            .filter((group) => group.items.length > 0)
            .map((group) => (
              <div key={group.groupKey ?? 'top'}>
                {group.groupKey && (
                  <div className="nav-group">{t(`menu:group.${group.groupKey}`)}</div>
                )}
                {group.items.map((item) => (
                  <NavLink
                    key={item.id}
                    to={item.path}
                    end={item.path === '/'}
                    data-nav={item.id}
                    onClick={() => setNavOpen(false)}
                  >
                    <Icon name={item.icon} />
                    {t(`menu:item.${item.labelKey}`)}
                  </NavLink>
                ))}
              </div>
            ))}
        </nav>
        <ThemeSwitcher />
      </aside>
      {navOpen && <div className="backdrop" onClick={() => setNavOpen(false)} aria-hidden="true" />}

      <div className="main">
        <header className="header">
          <button
            type="button"
            className="icon-btn menu-btn"
            aria-label={navOpen ? t('shell.closeMenu') : t('shell.menu')}
            aria-expanded={navOpen}
            onClick={() => setNavOpen((v) => !v)}
          >
            <Icon name="menu" />
          </button>
          <OrgSwitcher />
          <GlobalSearch />
          <div className="spacer" />
          <LanguageToggle />
          <NotificationBell />
          <Dropdown
            trigger={['click']}
            menu={{
              items: [
                { key: 'profile', label: t('shell.profile') },
                { key: 'preferences', label: t('shell.preferences') },
                { key: 'sessions', label: t('shell.mySessions') },
                { key: 'logins', label: t('shell.myLogins') },
                { type: 'divider' },
                { key: 'signout', label: t('shell.signOut'), icon: <Icon name="logout" /> },
              ],
              onClick: ({ key }) => {
                if (key === 'profile') void navigate('/profile');
                if (key === 'preferences') void navigate('/preferences');
                if (key === 'sessions') void navigate('/me/sessions');
                if (key === 'logins') void navigate('/me/logins');
                if (key === 'signout') void signOut();
              },
            }}
          >
            <button
              type="button"
              className="user"
              aria-label={t('shell.user')}
              data-testid="user-menu"
            >
              <span className="avatar">{initials(name)}</span>
              <div>
                <b>{name}</b>
                <small>{me.data?.profile.designation || t('shell.userNote')}</small>
              </div>
            </button>
          </Dropdown>
        </header>
        <main className="content" id="content" key={displayKey}>
          <Outlet />
        </main>
      </div>
    </div>
  );
}
