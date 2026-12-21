import { Button, Select } from 'antd';
import type { TableColumnsType } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';
import type { UserRow } from '@/api/accounts';
import { usePagedList, useAllRows } from '@/api/paged';
import type { Role } from '@/api/rbac';
import { DataTable } from '@/components/DataTable';
import { formatDateTime } from '@/components/datetime';
import { FilterBar } from '@/components/FilterBar';
import { PageHead } from '@/components/PageHead';
import { PermissionGate } from '@/components/PermissionGate';
import { StatusTag, activeStatus } from '@/components/StatusTag';
import { useListState } from '@/components/useListState';
import { UserFormModal } from './UserFormModal';

/** Users of the active organization: filter by status and role, open one for its tabs. */
export default function UsersPage() {
  const { t, i18n } = useTranslation('accounts');
  const navigate = useNavigate();
  const list = useListState<{ is_active?: string; role?: string }>({});
  const users = usePagedList<UserRow>('users', '/api/v1/users/', list.params);
  const roles = useAllRows<Role>('roles', '/api/v1/roles/', {}, true);
  const [creating, setCreating] = useState(false);

  const columns: TableColumnsType<UserRow> = [
    { title: t('username'), dataIndex: 'username', key: 'username', sorter: true },
    { title: t('displayName'), dataIndex: 'display_name', key: 'display_name', sorter: true },
    { title: t('email'), dataIndex: 'email', key: 'email' },
    { title: t('designation'), dataIndex: 'designation', key: 'designation' },
    {
      title: t('status'),
      dataIndex: 'is_active',
      key: 'is_active',
      render: (v: boolean) => <StatusTag status={activeStatus(v)} />,
    },
    {
      title: t('lastLogin'),
      dataIndex: 'last_login_at',
      key: 'last_login_at',
      sorter: true,
      render: (v: string | null) => formatDateTime(v, i18n.language),
    },
  ];

  return (
    <>
      <PageHead
        title={t('title')}
        note={t('note')}
        actions={
          <PermissionGate permission="users.user.create">
            <Button type="primary" onClick={() => setCreating(true)}>
              {t('newUser')}
            </Button>
          </PermissionGate>
        }
      />
      <div className="card">
        <FilterBar
          search={list.search}
          onSearch={list.setSearch}
          onReset={list.reset}
          searchLabel={t('searchPlaceholder')}
        >
          <Select
            allowClear
            placeholder={t('status')}
            aria-label={t('status')}
            value={list.filters.is_active}
            onChange={(v) => list.setFilter('is_active', v)}
            style={{ minWidth: 140 }}
            options={[
              { value: 'true', label: t('active', { ns: 'common' }) },
              { value: 'false', label: t('inactive', { ns: 'common' }) },
            ]}
          />
          <Select
            allowClear
            showSearch
            optionFilterProp="label"
            placeholder={t('role')}
            aria-label={t('role')}
            value={list.filters.role}
            onChange={(v) => list.setFilter('role', v)}
            style={{ minWidth: 180 }}
            options={(roles.data?.results ?? []).map((r) => ({
              value: r.id,
              label: (i18n.language === 'bn' && r.name_bn) || r.name_en,
            }))}
          />
        </FilterBar>
        <DataTable<UserRow>
          caption={t('title')}
          rowKey={(u) => u.id}
          columns={columns}
          rows={users.data?.results}
          total={users.data?.count ?? 0}
          state={list.table}
          onChange={list.setTable}
          loading={users.isLoading || users.isFetching}
          error={users.error}
          onRetry={() => void users.refetch()}
          emptyTitle={t('emptyTitle')}
          emptyText={t('emptyText')}
          hiddenByDefault={['designation']}
          onRowClick={(u) => void navigate(`/admin/users/${u.id}`)}
        />
      </div>
      <UserFormModal open={creating} onClose={() => setCreating(false)} />
    </>
  );
}
export { UsersPage as Component };
