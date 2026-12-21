import { Dropdown } from 'antd';
import { useEffect, useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { useQueryClient } from '@tanstack/react-query';
import { useMe } from '@/api/me';
import { setActiveOrganizationId, useActiveOrganizationId } from '@/api/organization';
import { Icon } from './icons';

/** Header organization switcher: lists the user's memberships, sets X-Organization-Id and remembers the choice. */
export function OrgSwitcher() {
  const { t, i18n } = useTranslation();
  const me = useMe();
  const stored = useActiveOrganizationId();
  const client = useQueryClient();
  const organizations = useMemo(() => me.data?.organizations ?? [], [me.data]);
  const current =
    organizations.find((o) => o.id === stored) ??
    organizations.find((o) => o.id === me.data?.permissions_organization) ??
    organizations.find((o) => o.is_default) ??
    organizations[0];

  // A remembered organization the user no longer belongs to would make every call a 403: drop it.
  useEffect(() => {
    if (me.data && stored && !organizations.some((o) => o.id === stored))
      setActiveOrganizationId(null);
  }, [me.data, stored, organizations]);

  const nameOf = (o: { name_en: string; name_bn: string }) =>
    (i18n.language === 'bn' && o.name_bn) || o.name_en;

  if (!current) {
    return (
      <span className="org" aria-label={t('shell.organization')}>
        <span className="badge">{t('shell.organization')}</span>
        <span className="full">
          <b>{t('shell.organizationPlaceholder')}</b>
        </span>
      </span>
    );
  }
  return (
    <Dropdown
      trigger={['click']}
      menu={{
        selectedKeys: [current.id],
        items: organizations.map((o) => ({ key: o.id, label: `${nameOf(o)} (${o.code})` })),
        onClick: ({ key }) => {
          if (key === current.id) return;
          setActiveOrganizationId(key);
          void client.invalidateQueries(); // every list is keyed by organization; this refreshes what is on screen
        },
      }}
    >
      <button
        type="button"
        className="org"
        title={t('shell.switchOrganization')}
        aria-label={`${t('shell.switchOrganization')}: ${nameOf(current)}`}
        data-testid="org-switcher"
      >
        <span className="badge">{current.code}</span>
        <span className="full">
          <b>{nameOf(current)}</b>
        </span>
        <Icon name="chevron" size={14} />
      </button>
    </Dropdown>
  );
}
