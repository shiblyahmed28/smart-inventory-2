import { useLocationUsage } from '@/api/documents';
import { CapacityMeter } from './CapacityMeter';
import { Alert, Button, Descriptions, Form, Input, Modal, Select, Space, Switch, Tree } from 'antd';
import type { DataNode } from 'antd/es/tree';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useLocationActions, useLocationLevels, useLocationTree } from '@/api/warehouses';
import type { LocationInput, LocationNode, Warehouse } from '@/api/warehouses';
import { OPERATIONAL_STATUSES } from '@/api/warehouses';
import { useCan } from '@/auth/useCan';
import { LocationTreeSelect } from '@/components/LocationTreeSelect';
import { applyServerErrors, required } from '@/components/formHelpers';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { localizeDigits } from '@/i18n/digits';
import { UomSelect } from '@/features/masterdata/selects';
import { PrintLabelsButton } from '@/features/identification/PrintLabelsButton';
import { BulkLocationsDialog } from './BulkLocationsDialog';
import { StatusChip } from './StatusChip';

type Dialog =
  | { kind: 'create'; parent: string | null }
  | { kind: 'edit' | 'move'; id: string }
  | { kind: 'bulk' }
  | null;

function findNode(nodes: LocationNode[], id: string): LocationNode | undefined {
  for (const n of nodes) {
    if (n.id === id) return n;
    const inner = findNode(n.children, id);
    if (inner) return inner;
  }
  return undefined;
}
const parentIds = (nodes: LocationNode[]): string[] =>
  nodes.flatMap((n) => (n.children.length > 0 ? [n.id, ...parentIds(n.children)] : []));
const subtreeIds = (node: LocationNode): string[] => [
  node.id,
  ...node.children.flatMap(subtreeIds),
];

/** The location tree of one warehouse: drag a place onto another to move it, or use "Move" (keyboard, phone). The
 * server refuses a cycle, a tree that gets too deep and a clash of codes. System places cannot be moved or edited. */
export function LocationsTab({ warehouse }: { warehouse: Warehouse }) {
  const { t, i18n } = useTranslation('warehouses');
  const can = useCan();
  const canManage = can('warehouses.location.manage', warehouse.id) && warehouse.is_active;
  const [showInactive, setShowInactive] = useState(false);
  const tree = useLocationTree(warehouse.id, showInactive);
  const levels = useLocationLevels(warehouse.id);
  const actions = useLocationActions();
  const [selected, setSelected] = useState<string | null>(null);
  // places the person folded; every other place with children is open, so a new child is always in view
  const [folded, setFolded] = useState<string[]>([]);
  const [dialog, setDialog] = useState<Dialog>(null);
  const [message, setMessage] = useState<string | null>(null);

  const data = useMemo(() => tree.data ?? [], [tree.data]);
  const node = selected ? findNode(data, selected) : undefined;
  const label = (n: LocationNode) => (i18n.language === 'bn' && n.name_bn) || n.name_en;

  const nodes = useMemo(() => {
    const convert = (n: LocationNode): DataNode => ({
      key: n.id,
      // a system place cannot be dragged and nothing is dropped into the "in transit" kind of place
      disabled: false,
      disableCheckbox: true,
      title: (
        <span className={n.is_active ? undefined : 'muted'}>
          <span className="mono">{n.code}</span>
          {label(n) ? ` · ${label(n)}` : ''}{' '}
          {n.system_type && <span className="chip">{t(n.is_virtual ? 'virtual' : 'system')}</span>}
          {n.is_active && n.status !== 'ACTIVE' && <StatusChip status={n.status} />}
          {!n.is_active && <StatusChip status="INACTIVE" />}
        </span>
      ),
      children: n.children.map(convert),
    });
    return data.map(convert);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, i18n.language, t]);

  const run = async (work: () => Promise<unknown>) => {
    setMessage(null);
    try {
      await work();
    } catch (error) {
      const text = (error as { localized?: () => string }).localized?.();
      setMessage(text ?? t('locations.failed'));
    }
  };

  const onDrop = (info: {
    dragNode: { key: unknown };
    node: { key: unknown };
    dropToGap: boolean;
  }) => {
    const dragged = findNode(data, String(info.dragNode.key));
    const target = findNode(data, String(info.node.key));
    if (!dragged || !target || dragged.system_type) return;
    const parent = info.dropToGap ? target.parent : target.id;
    if (parent === dragged.parent) return; // dropped where it already is
    void run(() => actions.move.mutateAsync({ id: dragged.id, parent }));
  };

  let body;
  if (tree.isLoading) body = <LoadingState />;
  else if (tree.isError)
    body = (
      <ErrorState
        title={t('locations.errorTitle')}
        text={t('locations.errorText')}
        onRetry={() => void tree.refetch()}
      />
    );
  else if (data.length === 0)
    body = <EmptyState title={t('locations.emptyTitle')} text={t('locations.emptyText')} />;
  else
    body = (
      <Tree
        showLine
        blockNode
        expandedKeys={parentIds(data).filter((id) => !folded.includes(id))}
        onExpand={(open) => setFolded(parentIds(data).filter((id) => !open.includes(id)))}
        treeData={nodes}
        draggable={
          canManage
            ? { icon: false, nodeDraggable: (n) => !findNode(data, String(n.key))?.system_type }
            : false
        }
        onDrop={onDrop}
        selectedKeys={selected ? [selected] : []}
        onSelect={(keys) => setSelected((keys[0] as string | undefined) ?? null)}
        aria-label={t('tabs.locations')}
      />
    );
  // a new warehouse has only its system places: say what to do next, under them
  const onlySystem = data.length > 0 && data.every((n) => n.system_type);

  const levelNames = (levels.data ?? []).map(
    (l) => (i18n.language === 'bn' && l.name_bn) || l.name_en,
  );

  return (
    <>
      <div className="tab-actions">
        <Space wrap>
          <Switch
            checked={showInactive}
            onChange={setShowInactive}
            aria-label={t('locations.showInactive')}
          />
          <span>{t('locations.showInactive')}</span>
          {levelNames.length > 0 && (
            <span className="chip" title={t('locations.levelsTitle')}>
              {levelNames.join(' › ')}
            </span>
          )}
        </Space>
        {canManage && (
          <Space wrap>
            <Button onClick={() => setDialog({ kind: 'bulk' })}>{t('locations.bulk')}</Button>
            <Button
              type="primary"
              onClick={() =>
                setDialog({
                  kind: 'create',
                  parent: selected && !node?.system_type ? selected : null,
                })
              }
            >
              {node && !node.system_type ? t('locations.addChild') : t('locations.add')}
            </Button>
          </Space>
        )}
      </div>
      {message && (
        <Alert
          type="error"
          showIcon
          closable
          title={message}
          style={{ marginBottom: 12 }}
          onClose={() => setMessage(null)}
        />
      )}
      {canManage && data.length > 0 && <div className="muted">{t('locations.dragHint')}</div>}
      <div className="split">
        <div>
          {body}
          {onlySystem && (
            <EmptyState title={t('locations.emptyTitle')} text={t('locations.emptyText')} />
          )}
        </div>
        <div className="card">
          {node ? (
            <LocationDetail
              warehouseId={warehouse.id}
              node={node}
              canManage={canManage && !node.system_type}
              onEdit={() => setDialog({ kind: 'edit', id: node.id })}
              onMove={() => setDialog({ kind: 'move', id: node.id })}
              onDeactivate={() => void run(() => actions.deactivate.mutateAsync(node.id))}
              onReactivate={() => void run(() => actions.reactivate.mutateAsync(node.id))}
            />
          ) : (
            <EmptyState title={t('locations.selectTitle')} text={t('locations.selectText')} />
          )}
        </div>
      </div>
      {dialog?.kind === 'bulk' && (
        <BulkLocationsDialog
          warehouse={warehouse}
          parent={selected && !node?.system_type ? selected : null}
          onClose={() => setDialog(null)}
        />
      )}
      {(dialog?.kind === 'create' || dialog?.kind === 'edit') && (
        <LocationForm
          warehouse={warehouse}
          editing={dialog.kind === 'edit' ? findNode(data, dialog.id) : undefined}
          parent={dialog.kind === 'create' ? dialog.parent : null}
          tree={data}
          levelNames={levelNames}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === 'move' && (
        <MoveDialog
          warehouse={warehouse}
          node={findNode(data, dialog.id)}
          onClose={() => setDialog(null)}
        />
      )}
    </>
  );
}

function LocationDetail({
  warehouseId,
  node,
  canManage,
  onEdit,
  onMove,
  onDeactivate,
  onReactivate,
}: {
  warehouseId: string;
  node: LocationNode;
  canManage: boolean;
  onEdit: () => void;
  onMove: () => void;
  onDeactivate: () => void;
  onReactivate: () => void;
}) {
  const { t, i18n } = useTranslation('warehouses');
  const level = (i18n.language === 'bn' && node.level_name_bn) || node.level_name_en;
  const digits = (v: string | number) => localizeDigits(v, i18n.language);
  const num = (v: string | null) => (v === null ? '—' : digits(Number(v)));
  const can = useCan();
  const allUsage = useLocationUsage(warehouseId, can('inventory.stock.view', warehouseId));
  const usage = allUsage.data?.find((u) => u.location === node.id);
  const measures = [
    { key: 'qty', capacity: node.capacity_qty, unit: node.capacity_uom_code ?? '' },
    { key: 'weight', capacity: node.capacity_weight, unit: t('loc.kg') },
    { key: 'volume', capacity: node.capacity_volume, unit: t('loc.m3') },
  ] as const;
  return (
    <>
      <Descriptions
        size="small"
        column={1}
        title={<span className="mono">{node.full_code}</span>}
        items={[
          {
            key: 'name',
            label: t('loc.name'),
            children: (i18n.language === 'bn' && node.name_bn) || node.name_en || '—',
          },
          {
            key: 'level',
            label: t('loc.level'),
            children: node.system_type ? t(node.is_virtual ? 'virtual' : 'system') : (level ?? '—'),
          },
          {
            key: 'status',
            label: t('columns.status'),
            children: <StatusChip status={node.is_active ? node.status : 'INACTIVE'} />,
          },
          {
            key: 'flags',
            label: t('loc.flags'),
            children:
              [node.is_pickable && t('loc.pickable'), node.is_receivable && t('loc.receivable')]
                .filter(Boolean)
                .join(' · ') || '—',
          },
          {
            key: 'cap',
            label: t('loc.capacity'),
            children:
              node.capacity_qty === null &&
              node.capacity_weight === null &&
              node.capacity_volume === null ? (
                t('loc.noCapacity')
              ) : (
                <div>
                  {measures.map(({ key, capacity, unit }) =>
                    capacity === null ? null : usage?.[key] ? (
                      <CapacityMeter
                        key={key}
                        label={t(`loc.measure.${key}`)}
                        measure={usage[key]}
                        unit={unit}
                      />
                    ) : (
                      <div key={key}>
                        {num(capacity)} {unit}
                      </div>
                    ),
                  )}
                </div>
              ),
          },
        ]}
      />
      <Space wrap style={{ marginTop: 12 }}>
        {/* this place and everything under it */}
        <PrintLabelsButton
          showCount
          targets={subtreeIds(node).map((id) => ({ type: 'LOCATION', id }))}
        />
      </Space>
      {canManage && (
        <Space wrap style={{ marginTop: 12 }}>
          <Button onClick={onEdit}>{t('edit', { ns: 'common' })}</Button>
          <Button onClick={onMove}>{t('locations.move')}</Button>
          {node.is_active ? (
            <Button danger onClick={onDeactivate}>
              {t('deactivate', { ns: 'common' })}
            </Button>
          ) : (
            <Button onClick={onReactivate}>{t('reactivate', { ns: 'common' })}</Button>
          )}
        </Space>
      )}
    </>
  );
}

function LocationForm({
  warehouse,
  editing,
  parent,
  tree,
  levelNames,
  onClose,
}: {
  warehouse: Warehouse;
  editing?: LocationNode;
  parent: string | null;
  tree: LocationNode[];
  levelNames: string[];
  onClose: () => void;
}) {
  const { t } = useTranslation('warehouses');
  const [form] = Form.useForm();
  const [problem, setProblem] = useState<string | null>(null);
  const actions = useLocationActions();
  const parentNode = parent ? findNode(tree, parent) : undefined;
  // the level this place sits at: one below its parent (depth 1 is the top)
  const depth = editing ? editing.depth : (parentNode?.depth ?? 0) + 1;
  const level = levelNames[depth - 1];

  const submit = async (v: Record<string, unknown>) => {
    setProblem(null);
    const text = (x: unknown) => (x === undefined || x === null || x === '' ? null : String(x));
    const body: LocationInput = {
      name_en: String(v.name_en ?? '').trim(),
      name_bn: String(v.name_bn ?? '').trim(),
      is_pickable: Boolean(v.is_pickable),
      is_receivable: Boolean(v.is_receivable),
      capacity_qty: text(v.capacity_qty),
      capacity_uom: text(v.capacity_qty) ? text(v.capacity_uom) : null,
      capacity_weight: text(v.capacity_weight),
      capacity_volume: text(v.capacity_volume),
    };
    try {
      if (editing)
        await actions.update.mutateAsync({
          id: editing.id,
          ...body,
          status: v.status as LocationInput['status'],
        });
      else
        await actions.create.mutateAsync({
          ...body,
          warehouse: warehouse.id,
          parent: (v.parent as string | null | undefined) ?? null,
          code: String(v.code ?? '').trim(),
        });
      onClose();
    } catch (error) {
      setProblem(applyServerErrors(form, error));
    }
  };

  return (
    <Modal
      open
      title={
        editing
          ? t('locations.editTitle', { code: editing.full_code })
          : t('locations.newTitle', { level: level ?? '' })
      }
      onCancel={onClose}
      onOk={() => form.submit()}
      okText={t('save', { ns: 'common' })}
      cancelText={t('cancel', { ns: 'common' })}
      confirmLoading={actions.create.isPending || actions.update.isPending}
      destroyOnHidden
    >
      <Form
        form={form}
        layout="vertical"
        onFinish={(v) => void submit(v)}
        initialValues={{
          code: editing?.code,
          name_en: editing?.name_en,
          name_bn: editing?.name_bn,
          parent,
          is_pickable: editing?.is_pickable ?? true,
          is_receivable: editing?.is_receivable ?? true,
          capacity_qty: editing?.capacity_qty ?? undefined,
          capacity_uom: editing?.capacity_uom ?? undefined,
          capacity_weight: editing?.capacity_weight ?? undefined,
          capacity_volume: editing?.capacity_volume ?? undefined,
          status: editing?.status ?? 'ACTIVE',
        }}
      >
        {!editing && (
          <Form.Item name="parent" label={t('loc.parent')} extra={t('loc.parentHint')}>
            <LocationTreeSelect warehouse={warehouse.id} />
          </Form.Item>
        )}
        <Form.Item
          name="code"
          label={t('loc.code')}
          rules={editing ? [] : [required(t)]}
          extra={editing ? t('loc.codeFixed') : t('loc.codeHint')}
        >
          <Input maxLength={20} disabled={Boolean(editing)} className="mono" />
        </Form.Item>
        <Form.Item name="name_en" label={t('form.nameEn')}>
          <Input maxLength={200} />
        </Form.Item>
        <Form.Item name="name_bn" label={t('form.nameBn')}>
          <Input maxLength={200} />
        </Form.Item>
        <div className="form-grid">
          <Form.Item name="is_pickable" label={t('loc.pickable')} valuePropName="checked">
            <Switch />
          </Form.Item>
          <Form.Item name="is_receivable" label={t('loc.receivable')} valuePropName="checked">
            <Switch />
          </Form.Item>
        </div>
        {editing && (
          <Form.Item name="status" label={t('columns.status')}>
            <Select
              options={OPERATIONAL_STATUSES.filter((s) => s !== 'INACTIVE').map((v) => ({
                value: v,
                label: t(`status.${v}`),
              }))}
            />
          </Form.Item>
        )}
        <div className="form-grid">
          <Form.Item name="capacity_qty" label={t('loc.capacityQty')}>
            <Input inputMode="decimal" />
          </Form.Item>
          <Form.Item name="capacity_uom" label={t('loc.capacityUom')}>
            <UomSelect />
          </Form.Item>
          <Form.Item name="capacity_weight" label={t('loc.capacityWeight')}>
            <Input inputMode="decimal" />
          </Form.Item>
          <Form.Item name="capacity_volume" label={t('loc.capacityVolume')}>
            <Input inputMode="decimal" />
          </Form.Item>
        </div>
        {problem && <Alert type="error" showIcon title={problem} />}
      </Form>
    </Modal>
  );
}

function MoveDialog({
  warehouse,
  node,
  onClose,
}: {
  warehouse: Warehouse;
  node: LocationNode | undefined;
  onClose: () => void;
}) {
  const { t } = useTranslation('warehouses');
  const [form] = Form.useForm();
  const [problem, setProblem] = useState<string | null>(null);
  const actions = useLocationActions();
  if (!node) return null;
  return (
    <Modal
      open
      title={t('locations.moveTitle', { code: node.full_code })}
      onCancel={onClose}
      onOk={() => form.submit()}
      okText={t('locations.move')}
      cancelText={t('cancel', { ns: 'common' })}
      confirmLoading={actions.move.isPending}
      destroyOnHidden
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={{ parent: node.parent }}
        onFinish={async (v) => {
          setProblem(null);
          try {
            await actions.move.mutateAsync({
              id: node.id,
              parent: (v.parent as string | null) ?? null,
            });
            onClose();
          } catch (error) {
            setProblem(applyServerErrors(form, error));
          }
        }}
      >
        <Form.Item name="parent" label={t('loc.newParent')} extra={t('loc.newParentHint')}>
          <LocationTreeSelect warehouse={warehouse.id} exclude={subtreeIds(node)} />
        </Form.Item>
        {problem && <Alert type="error" showIcon title={problem} />}
      </Form>
    </Modal>
  );
}
