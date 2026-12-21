import { Alert, Button, InputNumber, Select, TreeSelect } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { DOCUMENT_TYPES, useChainActions } from '@/api/approvals';
import type { DocumentTypeCode } from '@/api/approvals';
import { errorText } from '@/api/errors';
import { WarehousePicker } from '@/components/WarehousePicker';
import { localizeDigits } from '@/i18n/digits';
import { useChoices } from './common';

/** "Who would approve this sample document?" Asks nobody for anything. */
export function PreviewCard() {
  const { t, i18n } = useTranslation('workflow');
  const lang = i18n.language;
  const choices = useChoices(lang);
  const { preview } = useChainActions();
  const [type, setType] = useState<DocumentTypeCode>('adjustment');
  const [warehouse, setWarehouse] = useState<string | null>(null);
  const [requester, setRequester] = useState<string>();
  const [value, setValue] = useState<string | null>(null);
  const [ratio, setRatio] = useState<string | null>(null);
  const [categories, setCategories] = useState<string[]>([]);
  const result = preview.data;
  const n = (number: number) => localizeDigits(number, lang);

  const changed =
    <T,>(apply: (next: T) => void) =>
    (next: T) => {
      preview.reset(); // an answer to another question would mislead
      apply(next);
    };

  return (
    <section className="card stack" aria-label={t('preview.title')}>
      <h3>{t('preview.title')}</h3>
      <div className="import-options">
        <div>
          <label htmlFor="preview-type">{t('chains.type')}</label>
          <div>
            <Select
              id="preview-type"
              style={{ minWidth: 200 }}
              value={type}
              onChange={changed(setType)}
              options={DOCUMENT_TYPES.map((code) => ({ value: code, label: t(`types.${code}`) }))}
            />
          </div>
        </div>
        <div>
          <label htmlFor="preview-warehouse">{t('inbox.warehouse')}</label>
          <div>
            <WarehousePicker
              id="preview-warehouse"
              value={warehouse}
              onChange={changed(setWarehouse)}
            />
          </div>
        </div>
        <div>
          <label htmlFor="preview-requester">{t('inbox.requester')}</label>
          <div>
            <Select
              id="preview-requester"
              style={{ minWidth: 200 }}
              showSearch
              allowClear
              optionFilterProp="label"
              value={requester}
              onChange={changed(setRequester)}
              options={choices.users}
            />
          </div>
        </div>
        <div>
          <label htmlFor="preview-value">{t('preview.value')}</label>
          <div>
            <InputNumber
              id="preview-value"
              min="0"
              stringMode
              value={value}
              onChange={changed(setValue)}
            />
          </div>
        </div>
        <div>
          <label htmlFor="preview-ratio">{t('preview.qtyRatio')}</label>
          <div>
            <InputNumber
              id="preview-ratio"
              min="0"
              stringMode
              value={ratio}
              onChange={changed(setRatio)}
            />
          </div>
        </div>
        <div>
          <label htmlFor="preview-categories">{t('conditions.category_ids')}</label>
          <div>
            <TreeSelect
              id="preview-categories"
              style={{ minWidth: 200 }}
              multiple
              allowClear
              treeData={choices.categories}
              value={categories}
              onChange={changed(setCategories)}
            />
          </div>
        </div>
      </div>
      <div>
        <Button
          disabled={!warehouse}
          loading={preview.isPending}
          onClick={() =>
            preview.mutate({
              document_type: type,
              warehouse: warehouse as string,
              requester: requester ?? null,
              value,
              qty_ratio: ratio,
              category_ids: categories,
            })
          }
        >
          {t('preview.run')}
        </Button>
      </div>
      {preview.isError && <Alert type="error" showIcon title={errorText(preview.error)} />}
      {result && !result.workflow && (
        <Alert
          type={result.auto_approved ? 'info' : 'warning'}
          showIcon
          title={t(result.auto_approved ? 'preview.auto' : 'preview.none')}
        />
      )}
      {result?.workflow && (
        <div>
          <b>{(lang === 'bn' && result.workflow.name_bn) || result.workflow.name_en}</b>
          <ol>
            {result.steps.map((step) => (
              <li key={step.order}>
                {t(`mode.${step.mode}`, {
                  needed: n(step.needed),
                  count: n(step.approvers.length),
                })}
                :{' '}
                {step.approvers.length ? (
                  step.approvers.map((p) => p.name).join(', ')
                ) : (
                  <span className="muted">{t('preview.nobody')}</span>
                )}
                {step.approvers.length < step.needed && (
                  <Alert type="warning" showIcon title={t('preview.tooFew')} />
                )}
              </li>
            ))}
          </ol>
        </div>
      )}
    </section>
  );
}
