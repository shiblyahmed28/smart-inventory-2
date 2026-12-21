import { Alert, Button, Descriptions, Space, Table, Tabs } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useParams } from 'react-router';
import { useEffectiveAccess, useMembershipsOf, useUser, useUserActions } from '@/api/accounts';
import type { UserRow } from '@/api/accounts';
import { ApiError } from '@/api/errors';
import { useAssignmentActions } from '@/api/rbac';
import { useCan } from '@/auth/useCan';
import { AuditTrail } from '@/components/AuditTrail';
import { ConfirmDangerous } from '@/components/ConfirmDangerous';
import { LoginsTable } from '@/features/audit/LoginsTable';
import { SessionsTable } from '@/features/audit/SessionsTable';
import { PageHead } from '@/components/PageHead';
import { StatusTag, activeStatus } from '@/components/StatusTag';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { AssignModal } from '@/features/rbac/AssignModal';
import { ScopeChip } from '@/features/rbac/ScopeChip';
import { UserFormModal } from './UserFormModal';

/** One user: Profile · Memberships · Roles · Sessions. */
export default function UserDetailPage() {
  const { t } = useTranslation('accounts');
  const { id } = useParams();
  const user = useUser(id);
  const can = useCan();
  const actions = useUserActions();
  const [editing, setEditing] = useState(false);
  const [confirm, setConfirm] = useState<'deactivate' | 'reset' | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  if (user.isLoading) return <LoadingState />;
  if (user.isError || !user.data) {
    const notFound = user.error instanceof ApiError && user.error.status === 404;
    return (
      <>
        <PageHead title={t('detail.title')} />
        {notFound ? (
          <EmptyState title={t('detail.notFoundTitle')} text={t('detail.notFoundText')} />
        ) : (
          <ErrorState
            title={t('detail.errorTitle')}
            text={t('detail.errorText')}
            onRetry={() => void user.refetch()}
          />
        )}
        <Link to="/admin/users">{t('detail.back')}</Link>
      </>
    );
  }
  const u = user.data;

  return (
    <>
      <PageHead
        title={u.display_name || u.username}
        note={`${u.username}${u.is_super_admin ? ` · ${t('superAdmin')}` : ''}`}
        actions={
          <Space wrap>
            {can('users.user.edit') && (
              <Button onClick={() => setEditing(true)}>{t('edit', { ns: 'common' })}</Button>
            )}
            {can('users.user.reset_password') && u.is_active && (
              <Button onClick={() => setConfirm('reset')}>{t('detail.resetPassword')}</Button>
            )}
            {can('users.user.deactivate') &&
              (u.is_active ? (
                <Button danger onClick={() => setConfirm('deactivate')}>
                  {t('deactivate', { ns: 'common' })}
                </Button>
              ) : (
                <Button
                  loading={actions.reactivate.isPending}
                  onClick={() => actions.reactivate.mutate(u.id)}
                >
                  {t('reactivate', { ns: 'common' })}
                </Button>
              ))}
          </Space>
        }
      />
      {notice && (
        <Alert
          type="success"
          showIcon
          closable
          title={notice}
          style={{ marginBottom: 12 }}
          onClose={() => setNotice(null)}
        />
      )}
      <div className="card">
        <Tabs
          items={[
            { key: 'profile', label: t('detail.tabs.profile'), children: <ProfileTab user={u} /> },
            {
              key: 'memberships',
              label: t('detail.tabs.memberships'),
              children: <MembershipsTab id={u.id} />,
            },
            { key: 'roles', label: t('detail.tabs.roles'), children: <RolesTab user={u} /> },
            ...(can('users.session.force_logout')
              ? [
                  {
                    key: 'sessions',
                    label: t('detail.tabs.sessions'),
                    children: <SessionsTable mode="admin" userId={u.id} />,
                  },
                ]
              : []),
            ...(can('audit.login.view')
              ? [
                  {
                    key: 'logins',
                    label: t('detail.tabs.logins'),
                    children: <LoginsTable mode="admin" userId={u.id} />,
                  },
                ]
              : []),
            ...(can('audit.log.view')
              ? [
                  {
                    key: 'history',
                    label: t('detail.tabs.history'),
                    children: <AuditTrail objectType="accounts.user" objectId={u.id} />,
                  },
                ]
              : []),
          ]}
        />
      </div>
      <UserFormModal open={editing} user={u} onClose={() => setEditing(false)} />
      <ConfirmDangerous
        open={confirm === 'deactivate'}
        title={t('detail.deactivateTitle')}
        text={t('detail.deactivateText')}
        confirmWord={u.username}
        loading={actions.deactivate.isPending}
        onCancel={() => setConfirm(null)}
        onConfirm={() => actions.deactivate.mutate(u.id, { onSuccess: () => setConfirm(null) })}
      />
      <ConfirmDangerous
        open={confirm === 'reset'}
        title={t('detail.resetTitle')}
        text={t('detail.resetText')}
        confirmWord={u.username}
        loading={actions.resetPassword.isPending}
        onCancel={() => setConfirm(null)}
        onConfirm={() =>
          actions.resetPassword.mutate(u.id, {
            onSuccess: () => {
              setConfirm(null);
              setNotice(t('detail.resetSent'));
            },
          })
        }
      />
    </>
  );
}
export { UserDetailPage as Component };

function ProfileTab({ user }: { user: UserRow }) {
  const { t } = useTranslation('accounts');
  return (
    <Descriptions
      column={{ xs: 1, md: 2 }}
      items={[
        { key: 'u', label: t('username'), children: <span className="mono">{user.username}</span> },
        { key: 'n', label: t('displayName'), children: user.display_name || '—' },
        { key: 'e', label: t('email'), children: user.email || '—' },
        { key: 'd', label: t('designation'), children: user.designation || '—' },
        { key: 'p', label: t('phone'), children: user.phone || '—' },
        {
          key: 's',
          label: t('status'),
          children: <StatusTag status={activeStatus(user.is_active)} />,
        },
      ]}
    />
  );
}

function MembershipsTab({ id }: { id: string }) {
  const { t } = useTranslation('accounts');
  const memberships = useMembershipsOf(id);
  if (memberships.isError)
    return <ErrorState title={t('detail.errorTitle')} onRetry={() => void memberships.refetch()} />;
  return (
    <Table
      size="small"
      rowKey="id"
      loading={memberships.isLoading}
      pagination={false}
      dataSource={memberships.data?.results ?? []}
      scroll={{ x: 'max-content' }}
      locale={{ emptyText: <EmptyState title={t('detail.noMemberships')} /> }}
      columns={[
        { title: t('detail.membership'), dataIndex: 'username', key: 'username' },
        {
          title: t('detail.default'),
          dataIndex: 'is_default',
          key: 'is_default',
          render: (v: boolean) => (v ? t('yes', { ns: 'common' }) : '—'),
        },
        {
          title: t('status'),
          dataIndex: 'is_active',
          key: 'is_active',
          render: (v: boolean) => <StatusTag status={activeStatus(v)} />,
        },
      ]}
    />
  );
}

function RolesTab({ user }: { user: UserRow }) {
  const { t } = useTranslation('accounts');
  const can = useCan();
  const access = useEffectiveAccess(user.id);
  const revoke = useAssignmentActions().revoke;
  const [assigning, setAssigning] = useState(false);
  if (access.isLoading) return <LoadingState />;
  if (access.isError)
    return (
      <ErrorState
        title={t('detail.errorTitle')}
        text={t('detail.errorText')}
        onRetry={() => void access.refetch()}
      />
    );
  const rows = access.data?.assignments ?? [];
  return (
    <>
      <div className="card-head">
        <span className="muted">
          {t('detail.permissionCount', { count: access.data?.permissions.length ?? 0 })}
        </span>
        {can('rbac.assignment.manage') && (
          <Button size="small" type="primary" onClick={() => setAssigning(true)}>
            {t('detail.assignRole')}
          </Button>
        )}
      </div>
      <Table
        size="small"
        rowKey="id"
        pagination={false}
        dataSource={rows}
        scroll={{ x: 'max-content' }}
        locale={{ emptyText: <EmptyState title={t('detail.noRoles')} /> }}
        columns={[
          {
            title: t('role'),
            key: 'role',
            render: (_, a) => <span className="mono">{a.role_code}</span>,
          },
          {
            title: t('detail.scope'),
            key: 'scope',
            render: (_, a) => <ScopeChip assignment={a} />,
          },
          {
            title: t('detail.validTo'),
            dataIndex: 'valid_to',
            key: 'valid_to',
            render: (v: string | null) => v ?? '—',
          },
          {
            title: '',
            key: 'x',
            render: (_, a) =>
              can('rbac.assignment.manage') && (
                <Button
                  size="small"
                  danger
                  loading={revoke.isPending}
                  onClick={() => revoke.mutate(a.id)}
                >
                  {t('detail.revoke')}
                </Button>
              ),
          },
        ]}
      />
      <AssignModal open={assigning} user={user} onClose={() => setAssigning(false)} />
    </>
  );
}
