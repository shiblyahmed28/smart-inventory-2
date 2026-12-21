import { Button, Switch, Table } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { useTeam } from '@/api/warehouses';
import type { TeamMember, Warehouse } from '@/api/warehouses';
import { useCan } from '@/auth/useCan';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';

/** Who works in the warehouse, read from the role assignments in force today (D-051). Nothing is edited here: change
 * people under Users › role assignments. A warehouse has no in-charge field of its own. */
export function TeamTab({ warehouse }: { warehouse: Warehouse }) {
  const { t, i18n } = useTranslation('warehouses');
  const can = useCan();
  const [wide, setWide] = useState(false);
  const team = useTeam(warehouse.id, wide);
  const canSeeUsers = can('users.user.view');
  const roleName = (r: { name_en: string; name_bn: string }) =>
    (i18n.language === 'bn' && r.name_bn) || r.name_en;

  let body;
  if (team.isLoading) body = <LoadingState />;
  else if (team.isError)
    body = (
      <ErrorState
        title={t('team.errorTitle')}
        text={t('team.errorText')}
        onRetry={() => void team.refetch()}
      />
    );
  else if (!team.data || team.data.length === 0)
    body = <EmptyState title={t('team.emptyTitle')} text={t('team.emptyText')} />;
  else
    body = (
      <Table<TeamMember & { roleName: string }>
        size="small"
        pagination={false}
        rowKey="assignment"
        scroll={{ x: 'max-content' }}
        dataSource={team.data.flatMap((g) =>
          g.members.map((m) => ({ ...m, roleName: roleName(g.role) })),
        )}
        columns={[
          {
            title: t('team.person'),
            key: 'person',
            render: (_, m) => (
              <span>
                {canSeeUsers ? (
                  <Link to={`/admin/users/${m.user}`}>{m.display_name || m.username}</Link>
                ) : (
                  m.display_name || m.username
                )}{' '}
                <span className="muted mono">{m.username}</span>
              </span>
            ),
          },
          { title: t('team.role'), dataIndex: 'roleName', key: 'role' },
          {
            title: t('team.scope'),
            key: 'scope',
            render: (_, m) => (
              <span className="chip">
                {t(`team.scopes.${m.scope_mode}`, { defaultValue: m.scope_mode })}
              </span>
            ),
          },
          {
            title: t('team.validTo'),
            key: 'valid_to',
            render: (_, m) => m.valid_to ?? '—',
          },
        ]}
        aria-label={t('tabs.team')}
      />
    );

  return (
    <>
      <div className="tab-actions">
        <span className="muted">{t('team.note')}</span>
        <span>
          <Switch checked={wide} onChange={setWide} aria-label={t('team.includeWide')} />{' '}
          {t('team.includeWide')}
        </span>
      </div>
      {body}
      {canSeeUsers && (
        <div style={{ marginTop: 12 }}>
          <Link to="/admin/users">
            <Button size="small">{t('team.openUsers')}</Button>
          </Link>
        </div>
      )}
    </>
  );
}
