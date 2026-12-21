import { Alert, AutoComplete, Button, Form, Input, Modal, Popconfirm, Space, Table } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useTermActions, useTerminology } from '@/api/settings';
import type { Term } from '@/api/settings';
import { useCan } from '@/auth/useCan';
import { applyServerErrors, required } from '@/components/formHelpers';
import { PageHead } from '@/components/PageHead';
import { EmptyState, ErrorState } from '@/components/states';
import { labelKeys } from './terminology';

/** The organization's own words for labels of the interface, e.g. "Warehouses" -> "Stores". */
export default function TerminologyPage() {
  const { t } = useTranslation('settings');
  const terms = useTerminology();
  const actions = useTermActions();
  const can = useCan();
  const editable = can('settings.config.manage');
  const [dialog, setDialog] = useState<{ term: Term | null } | null>(null);

  return (
    <>
      <PageHead
        title={t('terminology.title')}
        note={t('terminology.note')}
        actions={
          editable && (
            <Button type="primary" onClick={() => setDialog({ term: null })}>
              {t('terminology.add')}
            </Button>
          )
        }
      />
      {terms.isError ? (
        <ErrorState title={t('terminology.errorTitle')} onRetry={() => void terms.refetch()} />
      ) : (
        <div className="card">
          <Table<Term>
            aria-label={t('terminology.title')}
            size="small"
            rowKey="id"
            loading={terms.isLoading}
            dataSource={terms.data ?? []}
            pagination={false}
            scroll={{ x: 'max-content' }}
            locale={{
              emptyText: (
                <EmptyState title={t('terminology.emptyTitle')} text={t('terminology.emptyText')} />
              ),
            }}
            columns={[
              {
                title: t('terminology.key'),
                key: 'key',
                render: (_, term) => <span className="mono">{term.key}</span>,
              },
              { title: t('terminology.en'), dataIndex: 'text_en', key: 'en' },
              { title: t('terminology.bn'), dataIndex: 'text_bn', key: 'bn' },
              ...(editable
                ? [
                    {
                      title: '',
                      key: 'actions',
                      render: (_: unknown, term: Term) => (
                        <Space>
                          <Button size="small" onClick={() => setDialog({ term })}>
                            {t('edit', { ns: 'common' })}
                          </Button>
                          <Popconfirm
                            title={t('terminology.removeTitle')}
                            okText={t('terminology.remove')}
                            cancelText={t('cancel', { ns: 'common' })}
                            onConfirm={() => actions.remove.mutate(term.id)}
                          >
                            <Button size="small" danger>
                              {t('terminology.remove')}
                            </Button>
                          </Popconfirm>
                        </Space>
                      ),
                    },
                  ]
                : []),
            ]}
          />
        </div>
      )}
      {dialog && <TermModal term={dialog.term} onClose={() => setDialog(null)} />}
    </>
  );
}
export { TerminologyPage as Component };

function TermModal({ term, onClose }: { term: Term | null; onClose: () => void }) {
  const { t, i18n } = useTranslation('settings');
  const actions = useTermActions();
  const [form] = Form.useForm<{ key: string; text_en?: string; text_bn?: string }>();
  const [problem, setProblem] = useState<string | null>(null);

  const submit = async () => {
    const values = await form.validateFields().catch(() => null);
    if (!values) return;
    setProblem(null);
    const texts = { text_en: values.text_en ?? '', text_bn: values.text_bn ?? '' };
    try {
      if (term) await actions.update.mutateAsync({ id: term.id, ...texts });
      else await actions.create.mutateAsync({ key: values.key, ...texts });
      onClose();
    } catch (error) {
      setProblem(applyServerErrors(form, error));
    }
  };

  return (
    <Modal
      open
      title={term ? t('terminology.editTitle') : t('terminology.add')}
      okText={t('save', { ns: 'common' })}
      cancelText={t('cancel', { ns: 'common' })}
      confirmLoading={actions.create.isPending || actions.update.isPending}
      onOk={() => void submit()}
      onCancel={onClose}
    >
      {problem && <Alert type="error" showIcon title={problem} style={{ marginBottom: 12 }} />}
      <Form form={form} layout="vertical" initialValues={term ?? {}}>
        <Form.Item
          name="key"
          label={t('terminology.key')}
          extra={t('terminology.keyHint')}
          rules={[required(t)]}
        >
          <AutoComplete
            disabled={term !== null}
            showSearch={{
              filterOption: (input, option) =>
                String(option?.label ?? '')
                  .toLowerCase()
                  .includes(input.toLowerCase()),
            }}
            options={labelKeys(i18n)}
          />
        </Form.Item>
        <Form.Item name="text_en" label={t('terminology.en')}>
          <Input maxLength={300} />
        </Form.Item>
        <Form.Item name="text_bn" label={t('terminology.bn')}>
          <Input maxLength={300} lang="bn" />
        </Form.Item>
      </Form>
    </Modal>
  );
}
