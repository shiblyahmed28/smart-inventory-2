import { Descriptions, Tag } from 'antd';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { useMe } from '@/api/me';
import { PageHead } from '@/components/PageHead';
import { ErrorState, LoadingState } from '@/components/states';

/** My profile: who I am, which organizations I belong to and what I may do here (read only). */
export default function ProfilePage() {
  const { t, i18n } = useTranslation('accounts');
  const me = useMe();
  if (me.isLoading) return <LoadingState />;
  if (me.isError || !me.data)
    return (
      <ErrorState
        title={t('profile.errorTitle')}
        text={t('profile.errorText')}
        onRetry={() => void me.refetch()}
      />
    );
  const m = me.data;
  return (
    <>
      <PageHead
        title={t('profile.title')}
        note={t('profile.note')}
        actions={<Link to="/preferences">{t('profile.preferences')}</Link>}
      />
      <div className="card">
        <Descriptions
          column={{ xs: 1, md: 2 }}
          items={[
            {
              key: 'u',
              label: t('username'),
              children: <span className="mono">{m.username}</span>,
            },
            { key: 'n', label: t('displayName'), children: m.display_name || '—' },
            { key: 'e', label: t('email'), children: m.email || '—' },
            { key: 'd', label: t('designation'), children: m.profile.designation || '—' },
            { key: 'p', label: t('phone'), children: m.profile.phone || '—' },
            {
              key: 'o',
              label: t('profile.organizations'),
              children: m.organizations.map((o) => (
                <Tag key={o.id}>{(i18n.language === 'bn' && o.name_bn) || o.name_en}</Tag>
              )),
            },
            {
              key: 'c',
              label: t('profile.permissions'),
              children: m.is_super_admin
                ? t('profile.everything')
                : t('detail.permissionCount', { count: m.permissions.length }),
            },
          ]}
        />
        <p className="muted">{t('profile.passwordNote')}</p>
      </div>
    </>
  );
}
export { ProfilePage as Component };
