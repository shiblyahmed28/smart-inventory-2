import { Alert, Button, Descriptions, Form, Input, Modal, Select, Space, Switch, Tree } from 'antd';
import type { DataNode } from 'antd/es/tree';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ORG_UNIT_TYPES, useOrgUnitActions, useOrgUnitTree } from '@/api/organizations';
import type { OrgUnitNode } from '@/api/organizations';
import { useCan } from '@/auth/useCan';
import { AttachmentList } from '@/components/AttachmentList';
import { AuditTrail } from '@/components/AuditTrail';
import { applyServerErrors, required } from '@/components/formHelpers';
import { PageHead } from '@/components/PageHead';
import { StatusTag, activeStatus } from '@/components/StatusTag';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { UnitSelect } from '@/components/UnitSelect';

type Dialog =
  { kind: 'create'; parent: string | null } | { kind: 'edit' | 'move'; id: string } | null;

function findNode(nodes: OrgUnitNode[], id: string): OrgUnitNode | undefined {
  for (const n of nodes) {
    if (n.id === id) return n;
    const inner = findNode(n.children, id);
    if (inner) return inner;
  }
  return undefined;
}

function descendants(node: OrgUnitNode): string[] {
  return node.children.flatMap((c) => [c.id, ...descendants(c)]);
}

/** The organization unit tree (company → divisions → …), with create, rename, move and deactivate. */
export default function OrgUnitsPage() {
  const { t, i18n } = useTranslation('organizations');
  const [showInactive, setShowInactive] = useState(false);
  const tree = useOrgUnitTree(showInactive);
  const actions = useOrgUnitActions();
  const can = useCan();
  const canManage = can('orgs.unit.manage');
  const [selected, setSelected] = useState<string | null>(null);
  const [dialog, setDialog] = useState<Dialog>(null);
  const [form] = Form.useForm();
  const [problem, setProblem] = useState<string | null>(null);

  const name = (n: { name_en: string; name_bn: string }) =>
    (i18n.language === 'bn' && n.name_bn) || n.name_en;
  const data = tree.data ?? [];
  const node = selected ? findNode(data, selected) : undefined;
  const nodes = useMemo(() => {
    const convert = (n: OrgUnitNode): DataNode => ({
      key: n.id,
      title: (
        <span className={n.is_active ? undefined : 'muted'}>
          <span className="mono">{n.code}</span> · {name(n)}
        </span>
      ),
      children: n.children.map(convert),
    });
    return data.map(convert);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, i18n.language]);

  const open = (next: Dialog) => {
    setProblem(null);
    form.resetFields();
    if (next?.kind === 'edit') {
      const n = findNode(data, next.id);
      if (n) form.setFieldsValue({ name_en: n.name_en, name_bn: n.name_bn, type: n.type });
    }
    if (next?.kind === 'create') form.setFieldsValue({ parent: next.parent, type: 'DEPARTMENT' });
    if (next?.kind === 'move') form.setFieldsValue({ parent: null });
    setDialog(next);
  };

  const submit = async (values: Record<string, unknown>) => {
    if (!dialog) return;
    setProblem(null);
    try {
      if (dialog.kind === 'create') await actions.create.mutateAsync(values as { name_en: string });
      if (dialog.kind === 'edit')
        await actions.update.mutateAsync({ id: dialog.id, ...(values as { name_en: string }) });
      if (dialog.kind === 'move')
        await actions.move.mutateAsync({
          id: dialog.id,
          parent: (values.parent as string | null) ?? null,
        });
      setDialog(null);
    } catch (error) {
      setProblem(applyServerErrors(form, error));
    }
  };

  let body;
  if (tree.isLoading) body = <LoadingState />;
  else if (tree.isError)
    body = (
      <ErrorState
        title={t('units.errorTitle')}
        text={t('units.errorText')}
        onRetry={() => void tree.refetch()}
      />
    );
  else if (data.length === 0)
    body = (
      <EmptyState
        title={t('units.emptyTitle')}
        text={canManage ? t('units.emptyText') : undefined}
      />
    );
  else
    body = (
      <Tree
        showLine
        blockNode
        defaultExpandAll
        key={`${data.length}-${showInactive}`}
        treeData={nodes}
        selectedKeys={selected ? [selected] : []}
        onSelect={(keys) => setSelected((keys[0] as string | undefined) ?? null)}
        aria-label={t('units.title')}
      />
    );

  return (
    <>
      <PageHead
        title={t('units.title')}
        note={t('units.note')}
        actions={
          canManage && (
            <Button type="primary" onClick={() => open({ kind: 'create', parent: selected })}>
              {selected ? t('units.addChild') : t('units.addRoot')}
            </Button>
          )
        }
      />
      <div className="split">
        <div className="card">
          <Space style={{ marginBottom: 12 }}>
            <Switch
              checked={showInactive}
              onChange={setShowInactive}
              aria-label={t('units.showInactive')}
            />
            <span>{t('units.showInactive')}</span>
          </Space>
          {body}
        </div>
        <div className="card">
          {node ? (
            <>
              <Descriptions
                size="small"
                column={1}
                title={name(node)}
                items={[
                  {
                    key: 'code',
                    label: t('units.code'),
                    children: <span className="mono">{node.code}</span>,
                  },
                  { key: 'en', label: t('nameEn'), children: node.name_en },
                  { key: 'bn', label: t('nameBn'), children: node.name_bn || '—' },
                  {
                    key: 'type',
                    label: t('units.type'),
                    children: t(`units.types.${node.type}`, { defaultValue: node.type }),
                  },
                  {
                    key: 'st',
                    label: t('units.status'),
                    children: <StatusTag status={activeStatus(node.is_active)} />,
                  },
                ]}
              />
              {canManage && (
                <Space wrap style={{ marginTop: 12 }}>
                  <Button onClick={() => open({ kind: 'edit', id: node.id })}>
                    {t('edit', { ns: 'common' })}
                  </Button>
                  <Button onClick={() => open({ kind: 'move', id: node.id })}>
                    {t('units.move')}
                  </Button>
                  {node.is_active ? (
                    <Button
                      danger
                      loading={actions.deactivate.isPending}
                      onClick={() => actions.deactivate.mutate(node.id)}
                    >
                      {t('deactivate', { ns: 'common' })}
                    </Button>
                  ) : (
                    <Button
                      loading={actions.reactivate.isPending}
                      onClick={() => actions.reactivate.mutate(node.id)}
                    >
                      {t('reactivate', { ns: 'common' })}
                    </Button>
                  )}
                </Space>
              )}
              <div className="stack detail-extras" key={node.id}>
                <AttachmentList ownerType="organizations.orgunit" ownerId={node.id} />
                <AuditTrail objectType="organizations.orgunit" objectId={node.id} />
              </div>
            </>
          ) : (
            <EmptyState title={t('units.pickTitle')} text={t('units.pickText')} />
          )}
        </div>
      </div>
      <Modal
        open={dialog !== null}
        title={t(`units.dialog.${dialog?.kind ?? 'create'}`)}
        onCancel={() => setDialog(null)}
        onOk={() => form.submit()}
        okText={t('save', { ns: 'common' })}
        cancelText={t('cancel', { ns: 'common' })}
        confirmLoading={
          actions.create.isPending || actions.update.isPending || actions.move.isPending
        }
        destroyOnHidden
      >
        <Form form={form} layout="vertical" onFinish={submit}>
          {dialog?.kind === 'create' && (
            <Form.Item name="code" label={t('units.code')} rules={[required(t)]}>
              <Input maxLength={30} />
            </Form.Item>
          )}
          {dialog?.kind !== 'move' && (
            <>
              <Form.Item name="name_en" label={t('nameEn')} rules={[required(t)]}>
                <Input maxLength={200} />
              </Form.Item>
              <Form.Item name="name_bn" label={t('nameBn')}>
                <Input maxLength={200} lang="bn" />
              </Form.Item>
              <Form.Item name="type" label={t('units.type')}>
                <Select
                  options={ORG_UNIT_TYPES.map((v) => ({ value: v, label: t(`units.types.${v}`) }))}
                />
              </Form.Item>
            </>
          )}
          {(dialog?.kind === 'create' || dialog?.kind === 'move') && (
            <Form.Item
              name="parent"
              label={t('units.parent')}
              extra={dialog.kind === 'move' ? t('units.moveNote') : undefined}
            >
              <UnitSelect
                exclude={
                  dialog.kind === 'move' && selected
                    ? [selected, ...(node ? descendants(node) : [])]
                    : []
                }
              />
            </Form.Item>
          )}
          {problem && <Alert type="error" showIcon title={problem} />}
        </Form>
      </Modal>
    </>
  );
}
export { OrgUnitsPage as Component };
