import { Alert, Button, Checkbox, Form, Input, Modal, Table, Tag } from 'antd';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useAllRows } from '@/api/paged';
import { useAllWarehouses } from '@/api/warehouses';
import {
  useAssignmentActions,
  usePermissionCatalogue,
  useRoleActions,
  useRoleAssignments,
} from '@/api/rbac';
import type { PermissionDef, Role } from '@/api/rbac';
import { errorText } from '@/api/errors';
import { useCan } from '@/auth/useCan';
import { applyServerErrors, required } from '@/components/formHelpers';
import { PageHead } from '@/components/PageHead';
import { PermissionGate } from '@/components/PermissionGate';
import { StatusTag, activeStatus } from '@/components/StatusTag';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { AssignModal } from './AssignModal';
import { ScopeChip } from './ScopeChip';

/** Roles list (left) and role editor (right), like docs/mockup/theme.html#roles. */
export default function RolesPage() {
  const { t, i18n } = useTranslation('rbac');
  const roles = useAllRows<Role>('roles', '/api/v1/roles/');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const rows = useMemo(() => roles.data?.results ?? [], [roles.data]);
  const selected = rows.find((r) => r.id === selectedId) ?? rows[0] ?? null;
  const name = (r: { name_en: string; name_bn: string }) =>
    (i18n.language === 'bn' && r.name_bn) || r.name_en;

  let list;
  if (roles.isLoading) list = <LoadingState />;
  else if (roles.isError)
    list = (
      <ErrorState
        title={t('errorTitle')}
        text={t('errorText')}
        onRetry={() => void roles.refetch()}
      />
    );
  else if (rows.length === 0) list = <EmptyState title={t('emptyTitle')} text={t('emptyText')} />;
  else
    list = (
      <ul className="role-list" aria-label={t('title')}>
        {rows.map((r) => (
          <li key={r.id}>
            <button
              type="button"
              className="role-item"
              aria-current={r.id === selected?.id}
              onClick={() => setSelectedId(r.id)}
            >
              <b>{name(r)}</b>
              <span className="muted">
                {t('permissionCount', { count: r.permissions.length })}
                {r.is_system && ` · ${t('system')}`}
              </span>
              {!r.is_active && <StatusTag status="inactive" />}
            </button>
          </li>
        ))}
      </ul>
    );

  return (
    <>
      <PageHead
        title={t('title')}
        note={t('note')}
        actions={
          <PermissionGate permission="rbac.role.create">
            <Button type="primary" onClick={() => setCreating(true)}>
              {t('newRole')}
            </Button>
          </PermissionGate>
        }
      />
      <div className="split">
        <div className="card">{list}</div>
        <div>
          {selected ? (
            <RoleEditor key={selected.id} role={selected} />
          ) : (
            <div className="card">
              <EmptyState title={t('pickTitle')} text={t('pickText')} />
            </div>
          )}
        </div>
      </div>
      <NewRoleModal
        open={creating}
        onClose={(id) => {
          setCreating(false);
          if (id) setSelectedId(id);
        }}
      />
    </>
  );
}
export { RolesPage as Component };

function NewRoleModal(props: { open: boolean; onClose: (createdId?: string) => void }) {
  return props.open ? <NewRoleDialog {...props} /> : null; // fresh form state every time it opens
}

function NewRoleDialog({
  open,
  onClose,
}: {
  open: boolean;
  onClose: (createdId?: string) => void;
}) {
  const { t } = useTranslation('rbac');
  const [form] = Form.useForm();
  const actions = useRoleActions();
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <Modal
      open={open}
      title={t('newRole')}
      onCancel={() => onClose()}
      onOk={() => form.submit()}
      okText={t('create', { ns: 'common' })}
      cancelText={t('cancel', { ns: 'common' })}
      confirmLoading={actions.create.isPending}
      destroyOnHidden
    >
      <Form
        form={form}
        layout="vertical"
        onFinish={async (values) => {
          setProblem(null);
          try {
            const role = await actions.create.mutateAsync(values);
            onClose(role.id);
          } catch (error) {
            setProblem(applyServerErrors(form, error));
          }
        }}
      >
        <Form.Item name="code" label={t('code')} rules={[required(t)]} extra={t('codeNote')}>
          <Input maxLength={50} />
        </Form.Item>
        <Form.Item name="name_en" label={t('nameEn')} rules={[required(t)]}>
          <Input maxLength={200} />
        </Form.Item>
        <Form.Item name="name_bn" label={t('nameBn')}>
          <Input maxLength={200} lang="bn" />
        </Form.Item>
        {problem && <Alert type="error" showIcon title={problem} />}
      </Form>
    </Modal>
  );
}

function RoleEditor({ role }: { role: Role }) {
  const { t, i18n } = useTranslation('rbac');
  const can = useCan();
  const canEdit = can('rbac.role.edit');
  const catalogue = usePermissionCatalogue();
  const actions = useRoleActions();
  const [checked, setChecked] = useState<string[]>(role.permissions);
  const [nameEn, setNameEn] = useState(role.name_en);
  const [nameBn, setNameBn] = useState(role.name_bn);
  const [filter, setFilter] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [assigning, setAssigning] = useState(false);

  const dirty =
    nameEn !== role.name_en ||
    nameBn !== role.name_bn ||
    checked.length !== role.permissions.length ||
    checked.some((c) => !role.permissions.includes(c));

  const groups = useMemo(() => {
    const needle = filter.trim().toLowerCase();
    const byModule = new Map<string, PermissionDef[]>();
    for (const p of catalogue.data ?? []) {
      const label = `${p.code} ${p.name_en} ${p.name_bn}`.toLowerCase();
      if (needle && !label.includes(needle)) continue;
      byModule.set(p.module, [...(byModule.get(p.module) ?? []), p]);
    }
    return [...byModule.entries()].sort(([a], [b]) => a.localeCompare(b));
  }, [catalogue.data, filter]);

  const save = async () => {
    setProblem(null);
    setSaved(false);
    try {
      if (nameEn !== role.name_en || nameBn !== role.name_bn)
        await actions.update.mutateAsync({ id: role.id, name_en: nameEn, name_bn: nameBn });
      if (
        checked.length !== role.permissions.length ||
        checked.some((c) => !role.permissions.includes(c))
      )
        await actions.setPermissions.mutateAsync({ id: role.id, permissions: checked });
      setSaved(true);
    } catch (error) {
      setProblem(errorText(error)); // the server's message in the language the user reads now
    }
  };

  const assignments = useRoleAssignments(role.id);
  const revoke = useAssignmentActions().revoke;

  return (
    <div className="stack">
      <div className="card">
        <div className="card-head">
          <div>
            <h2>{(i18n.language === 'bn' && role.name_bn) || role.name_en}</h2>
            <div className="muted">
              <span className="mono">{role.code}</span> ·{' '}
              {t('defaultScope', { scope: t(`scope.${role.default_scope_type}`) })}
              <DefaultWarehouses role={role} />
              {' · '}
              <StatusTag status={activeStatus(role.is_active)} />
            </div>
          </div>
          {canEdit && (
            <div className="actions">
              {role.is_active ? (
                <Button
                  danger
                  loading={actions.deactivate.isPending}
                  onClick={() => actions.deactivate.mutate(role.id)}
                >
                  {t('deactivate', { ns: 'common' })}
                </Button>
              ) : (
                <Button
                  loading={actions.reactivate.isPending}
                  onClick={() => actions.reactivate.mutate(role.id)}
                >
                  {t('reactivate', { ns: 'common' })}
                </Button>
              )}
              <Button
                type="primary"
                disabled={!dirty}
                loading={actions.update.isPending || actions.setPermissions.isPending}
                onClick={() => void save()}
              >
                {t('save', { ns: 'common' })}
              </Button>
            </div>
          )}
        </div>
        {problem && (
          <Alert type="error" showIcon title={problem} role="alert" style={{ marginTop: 12 }} />
        )}
        {saved && <Alert type="success" showIcon title={t('saved')} style={{ marginTop: 12 }} />}
        <div className="form-grid" style={{ marginTop: 12 }}>
          <label>
            {t('nameEn')}
            <Input
              value={nameEn}
              onChange={(e) => {
                setNameEn(e.target.value);
                setSaved(false);
              }}
              disabled={!canEdit}
              maxLength={200}
            />
          </label>
          <label>
            {t('nameBn')}
            <Input
              value={nameBn}
              onChange={(e) => {
                setNameBn(e.target.value);
                setSaved(false);
              }}
              disabled={!canEdit}
              maxLength={200}
              lang="bn"
            />
          </label>
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <h2>{t('permissions')}</h2>
          <Input
            allowClear
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder={t('filterPlaceholder')}
            aria-label={t('filterPlaceholder')}
            style={{ maxWidth: 220 }}
          />
        </div>
        {catalogue.isLoading ? (
          <LoadingState />
        ) : catalogue.isError ? (
          <ErrorState
            title={t('errorTitle')}
            text={t('errorText')}
            onRetry={() => void catalogue.refetch()}
          />
        ) : groups.length === 0 ? (
          <EmptyState title={t('noPermissions')} />
        ) : (
          <div className="perm-groups">
            {groups.map(([module, perms]) => (
              <fieldset key={module} className="perm-group">
                <legend>{module}</legend>
                {perms.map((p) => (
                  <div key={p.code}>
                    <Checkbox
                      checked={checked.includes(p.code)}
                      disabled={!canEdit}
                      onChange={(e) => {
                        setSaved(false);
                        setChecked((c) =>
                          e.target.checked ? [...c, p.code] : c.filter((x) => x !== p.code),
                        );
                      }}
                    >
                      {(i18n.language === 'bn' && p.name_bn) || p.name_en}
                      {p.is_sensitive && (
                        <Tag color="warning" style={{ marginInlineStart: 6 }}>
                          {t('sensitive')}
                        </Tag>
                      )}
                      <div className="muted mono">{p.code}</div>
                    </Checkbox>
                  </div>
                ))}
              </fieldset>
            ))}
          </div>
        )}
      </div>

      <div className="card">
        <div className="card-head">
          <h2>{t('assignments')}</h2>
          <PermissionGate permission="rbac.assignment.manage">
            <Button size="small" onClick={() => setAssigning(true)}>
              {t('assign.button')}
            </Button>
          </PermissionGate>
        </div>
        <Table
          size="small"
          rowKey="id"
          loading={assignments.isLoading}
          dataSource={assignments.data?.results ?? []}
          pagination={false}
          locale={{ emptyText: <EmptyState title={t('noAssignments')} /> }}
          columns={[
            { title: t('assign.user'), dataIndex: 'username', key: 'username' },
            {
              title: t('assign.scope'),
              key: 'scope',
              render: (_, a) => <ScopeChip assignment={a} />,
            },
            {
              title: '',
              key: 'actions',
              render: (_, a) =>
                can('rbac.assignment.manage') && (
                  <Button size="small" danger onClick={() => revoke.mutate(a.id)}>
                    {t('assign.revoke')}
                  </Button>
                ),
            },
          ]}
        />
        {assignments.isError && (
          <ErrorState title={t('errorTitle')} onRetry={() => void assignments.refetch()} />
        )}
        <Alert style={{ marginTop: 12 }} type="info" showIcon title={t('assign.grantNote')} />
      </div>
      <AssignModal open={assigning} role={role} onClose={() => setAssigning(false)} />
    </div>
  );
}

/** The warehouses a role reaches by default, by code (only for a WAREHOUSES default, and only for a person who may
 * see warehouses). Read-only: the list is set through the API. */
function DefaultWarehouses({ role }: { role: Role }) {
  const { t } = useTranslation('rbac');
  const can = useCan();
  const ids = role.default_warehouses ?? [];
  const show = role.default_scope_type === 'WAREHOUSES' && ids.length > 0;
  const warehouses = useAllWarehouses(show && can('warehouses.warehouse.view'));
  if (!show || !warehouses.data) return null;
  const codes = warehouses.data.results.filter((w) => ids.includes(w.id)).map((w) => w.code);
  if (codes.length === 0) return null;
  return <> ({t('defaultWarehouses', { codes: codes.join(', ') })})</>;
}
