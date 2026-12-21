import { Alert, Button, Descriptions, Form, Input, Modal, Space, Switch, Tree } from 'antd';
import type { DataNode } from 'antd/es/tree';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  localName,
  useCategoryTree,
  useMasterActions,
  useMoveCategory,
  useRecord,
} from '@/api/masterdata';
import type { Category, CategoryNode } from '@/api/masterdata';
import { useCan } from '@/auth/useCan';
import { applyServerErrors, required } from '@/components/formHelpers';
import { PageHead } from '@/components/PageHead';
import { StatusTag, activeStatus } from '@/components/StatusTag';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { CategoryTreeSelect } from './selects';

type Dialog =
  { kind: 'create'; parent: string | null } | { kind: 'edit' | 'move'; id: string } | null;

function findNode(nodes: CategoryNode[], id: string): CategoryNode | undefined {
  for (const n of nodes) {
    if (n.id === id) return n;
    const inner = findNode(n.children, id);
    if (inner) return inner;
  }
  return undefined;
}
const descendants = (node: CategoryNode): string[] =>
  node.children.flatMap((c) => [c.id, ...descendants(c)]);

/** The category tree. Drag a category onto another to make it a child, or between two to make it a sibling; the
 * "Move" button does the same for keyboards and phones. The server refuses a cycle and a tree that gets too deep. */
export default function CategoriesPage() {
  const { t, i18n } = useTranslation('masterdata');
  const [showInactive, setShowInactive] = useState(false);
  const tree = useCategoryTree(showInactive);
  const actions = useMasterActions<Record<string, unknown>>('categories');
  const move = useMoveCategory();
  const can = useCan();
  const canManage = can('masterdata.category.manage');
  const [selected, setSelected] = useState<string | null>(null);
  const [dialog, setDialog] = useState<Dialog>(null);
  const [form] = Form.useForm();
  const [problem, setProblem] = useState<string | null>(null);

  const data = useMemo(() => tree.data ?? [], [tree.data]);
  const node = selected ? findNode(data, selected) : undefined;
  const full = useRecord<Category>('categories', node?.id);
  const nodes = useMemo(() => {
    const convert = (n: CategoryNode): DataNode => ({
      key: n.id,
      title: (
        <span className={n.is_active ? undefined : 'muted'}>
          <span className="mono">{n.code}</span> · {localName(n, i18n.language)}
        </span>
      ),
      children: n.children.map(convert),
    });
    return data.map(convert);
  }, [data, i18n.language]);

  const open = (next: Dialog) => {
    setProblem(null);
    form.resetFields();
    if (next?.kind === 'edit') {
      const n = findNode(data, next.id);
      if (n)
        form.setFieldsValue({
          name_en: n.name_en,
          name_bn: n.name_bn,
          sku_prefix: full.data?.sku_prefix ?? '',
        });
    }
    if (next?.kind === 'create') form.setFieldsValue({ parent: next.parent });
    if (next?.kind === 'move') form.setFieldsValue({ parent: node?.parent ?? null });
    setDialog(next);
  };

  const submit = async (values: Record<string, unknown>) => {
    if (!dialog) return;
    setProblem(null);
    try {
      if (dialog.kind === 'create')
        await actions.create.mutateAsync({ ...values, parent: values.parent ?? null });
      if (dialog.kind === 'edit') await actions.update.mutateAsync({ id: dialog.id, ...values });
      if (dialog.kind === 'move')
        await move.mutateAsync({ id: dialog.id, parent: (values.parent as string | null) ?? null });
      setDialog(null);
    } catch (error) {
      setProblem(applyServerErrors(form, error));
    }
  };

  const onDrop = (info: {
    dragNode: { key: unknown };
    node: { key: unknown };
    dropToGap: boolean;
  }) => {
    const dragged = String(info.dragNode.key);
    const target = String(info.node.key);
    const parent = info.dropToGap ? (findNode(data, target)?.parent ?? null) : target;
    if (parent === (findNode(data, dragged)?.parent ?? null)) return; // dropped where it already is
    move.mutate({ id: dragged, parent });
  };

  let body;
  if (tree.isLoading) body = <LoadingState />;
  else if (tree.isError)
    body = (
      <ErrorState
        title={t('categories.errorTitle')}
        text={t('categories.errorText')}
        onRetry={() => void tree.refetch()}
      />
    );
  else if (data.length === 0)
    body = (
      <EmptyState
        title={t('categories.emptyTitle')}
        text={canManage ? t('categories.emptyText') : undefined}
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
        draggable={canManage}
        onDrop={onDrop}
        selectedKeys={selected ? [selected] : []}
        onSelect={(keys) => setSelected((keys[0] as string | undefined) ?? null)}
        aria-label={t('categories.title')}
      />
    );

  return (
    <>
      <PageHead
        title={t('categories.title')}
        note={t('categories.note')}
        actions={
          canManage && (
            <Button type="primary" onClick={() => open({ kind: 'create', parent: selected })}>
              {selected ? t('categories.addChild') : t('categories.addRoot')}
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
              aria-label={t('showInactive')}
            />
            <span>{t('showInactive')}</span>
          </Space>
          {canManage && data.length > 0 && <div className="muted">{t('categories.dragHint')}</div>}
          {body}
        </div>
        <div className="card">
          {node ? (
            <>
              <Descriptions
                size="small"
                column={1}
                title={localName(node, i18n.language)}
                items={[
                  {
                    key: 'code',
                    label: t('code'),
                    children: <span className="mono">{node.code}</span>,
                  },
                  { key: 'en', label: t('nameEn'), children: node.name_en },
                  { key: 'bn', label: t('nameBn'), children: node.name_bn || '—' },
                  {
                    key: 'prefix',
                    label: t('skuPrefix'),
                    children: full.data?.sku_prefix ? (
                      <span className="mono">{full.data.sku_prefix}</span>
                    ) : (
                      '—'
                    ),
                  },
                  { key: 'depth', label: t('categories.depth'), children: node.depth },
                  {
                    key: 'st',
                    label: t('status'),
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
                    {t('categories.move')}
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
            </>
          ) : (
            <EmptyState title={t('categories.pickTitle')} text={t('categories.pickText')} />
          )}
        </div>
      </div>
      <Modal
        open={dialog !== null}
        title={t(`categories.dialog.${dialog?.kind ?? 'create'}`)}
        onCancel={() => setDialog(null)}
        onOk={() => form.submit()}
        okText={t('save', { ns: 'common' })}
        cancelText={t('cancel', { ns: 'common' })}
        confirmLoading={actions.create.isPending || actions.update.isPending || move.isPending}
        destroyOnHidden
      >
        <Form form={form} layout="vertical" onFinish={submit}>
          {dialog?.kind === 'create' && (
            <Form.Item name="code" label={t('code')} rules={[required(t)]} extra={t('codeHint')}>
              <Input maxLength={40} className="mono" />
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
              <Form.Item name="sku_prefix" label={t('skuPrefix')} extra={t('skuPrefixHint')}>
                <Input maxLength={20} className="mono" />
              </Form.Item>
            </>
          )}
          {(dialog?.kind === 'create' || dialog?.kind === 'move') && (
            <Form.Item
              name="parent"
              label={t('categories.parent')}
              extra={dialog.kind === 'move' ? t('categories.moveNote') : undefined}
            >
              <CategoryTreeSelect
                exclude={dialog.kind === 'move' && node ? [node.id, ...descendants(node)] : []}
              />
            </Form.Item>
          )}
          {problem && <Alert type="error" showIcon title={problem} />}
        </Form>
      </Modal>
    </>
  );
}
export { CategoriesPage as Component };
