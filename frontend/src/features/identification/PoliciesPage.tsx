import { App, Button, Form, Segmented, Select, Table } from 'antd';
import { useTranslation } from 'react-i18next';
import { errorText } from '@/api/errors';
import {
  POLICY_VALUES,
  TECHNOLOGIES,
  usePolicies,
  useRemovePolicy,
  useSetPolicy,
} from '@/api/labels';
import type { Policy, PolicyBody, PolicyLevel, PolicyValue, Technology } from '@/api/labels';
import { ItemPicker } from '@/components/ItemPicker';
import { PageHead } from '@/components/PageHead';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { WarehousePicker } from '@/components/WarehousePicker';
import { ItemTypeSelect } from '@/features/masterdata/selects';

const EXCEPTION_LEVELS: PolicyLevel[] = ['WAREHOUSE', 'ITEM_TYPE', 'ITEM'];
const TARGETS = { WAREHOUSE: WarehousePicker, ITEM_TYPE: ItemTypeSelect, ITEM: ItemPicker };

/** Where scanning is off, allowed or demanded (CONCEPT §35), like `theme.html#settings`. */
export default function PoliciesPage() {
  const { t } = useTranslation('identification');
  const { message } = App.useApp();
  const policies = usePolicies();
  const set = useSetPolicy();
  const remove = useRemovePolicy();

  const head = <PageHead title={t('policy.title')} note={t('policy.note')} />;
  if (policies.isError)
    return (
      <>
        {head}
        <ErrorState title={t('policy.error')} onRetry={() => void policies.refetch()} />
      </>
    );
  if (!policies.data)
    return (
      <>
        {head}
        <LoadingState />
      </>
    );

  const rows = policies.data.results;
  const save = (body: PolicyBody) =>
    set.mutate(body, {
      onSuccess: () => void message.success(t('policy.saved')),
      onError: (error) => void message.error(errorText(error)),
    });
  const options = POLICY_VALUES.map((value) => ({ value, label: t(`policy.values.${value}`) }));
  const everywhere = (technology: Technology): PolicyValue =>
    rows.find((r) => r.level === 'ORGANIZATION' && r.technology === technology)?.value ??
    'OPTIONAL';
  const exceptions = rows.filter((r) => r.level !== 'ORGANIZATION');

  return (
    <>
      {head}
      <div className="stack">
        <div className="card">
          <div className="card-head">
            <h2>{t('policy.everywhere')}</h2>
          </div>
          {TECHNOLOGIES.map((technology) => (
            <div className="policy-row" key={technology}>
              <span>{t(`policy.tech.${technology}`)}</span>
              <Segmented<PolicyValue>
                aria-label={t(`policy.tech.${technology}`)}
                value={everywhere(technology)}
                options={options}
                disabled={set.isPending}
                onChange={(value) =>
                  save({ technology, level: 'ORGANIZATION', target_id: null, value })
                }
              />
            </div>
          ))}
        </div>
        <div className="card">
          <div className="card-head">
            <h2>{t('policy.exceptions')}</h2>
          </div>
          <AddRule onAdd={save} busy={set.isPending} />
          <Table<Policy>
            aria-label={t('policy.exceptions')}
            size="small"
            rowKey="id"
            dataSource={exceptions}
            pagination={false}
            scroll={{ x: 'max-content' }}
            locale={{ emptyText: <EmptyState title={t('policy.noExceptions')} /> }}
            columns={[
              { title: t('policy.level'), key: 'level', render: (_, x) => t(`policy.levels.${x.level}`) }, // prettier-ignore
              { title: t('policy.appliesTo'), key: 'target', render: (_, x) => <span className="mono">{x.target_label}</span> }, // prettier-ignore
              { title: t('policy.technology'), key: 'technology', render: (_, x) => t(`policy.tech.${x.technology}`) }, // prettier-ignore
              { title: t('policy.value'), key: 'value', render: (_, x) => t(`policy.values.${x.value}`) }, // prettier-ignore
              {
                title: '',
                key: 'remove',
                render: (_, x) => (
                  <Button
                    type="link"
                    onClick={() =>
                      remove.mutate(x.id, {
                        onError: (error) => void message.error(errorText(error)),
                      })
                    }
                  >
                    {t('policy.remove')}
                  </Button>
                ),
              },
            ]}
          />
        </div>
      </div>
    </>
  );
}
export { PoliciesPage as Component };

interface RuleValues {
  level: PolicyLevel;
  target_id?: string | null;
  technology: Technology;
  value: PolicyValue;
}

function AddRule({ onAdd, busy }: { onAdd: (body: PolicyBody) => void; busy: boolean }) {
  const { t } = useTranslation('identification');
  const [form] = Form.useForm<RuleValues>();
  const level = Form.useWatch('level', form) ?? 'WAREHOUSE';
  const Target = TARGETS[level as keyof typeof TARGETS];
  return (
    <Form<RuleValues>
      form={form}
      layout="vertical"
      className="policy-add"
      initialValues={{ level: 'WAREHOUSE', technology: 'BARCODE', value: 'REQUIRED' }}
      onValuesChange={(changed) => changed.level && form.setFieldValue('target_id', null)}
      onFinish={(v) => onAdd({ ...v, target_id: v.target_id ?? null })}
    >
      <Form.Item name="level" label={t('policy.level')}>
        <Select
          options={EXCEPTION_LEVELS.map((x) => ({ value: x, label: t(`policy.levels.${x}`) }))}
        />
      </Form.Item>
      <Form.Item
        name="target_id"
        label={t('policy.target')}
        rules={[{ required: true, message: t('policy.choose') }]}
      >
        <Target key={level} />
      </Form.Item>
      <Form.Item name="technology" label={t('policy.technology')}>
        <Select options={TECHNOLOGIES.map((x) => ({ value: x, label: t(`policy.tech.${x}`) }))} />
      </Form.Item>
      <Form.Item name="value" label={t('policy.value')}>
        <Select
          options={POLICY_VALUES.map((x) => ({ value: x, label: t(`policy.values.${x}`) }))}
        />
      </Form.Item>
      <Button type="primary" htmlType="submit" loading={busy}>
        {t('policy.add')}
      </Button>
    </Form>
  );
}
