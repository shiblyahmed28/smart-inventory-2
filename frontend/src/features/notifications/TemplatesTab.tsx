import { Alert, Button, Input, Select, Space } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ApiError, errorText } from '@/api/errors';
import { CHANNELS, useEventTypes, useTemplateActions, useTemplates } from '@/api/notifications';
import type { Channel, EventType, Template } from '@/api/notifications';
import { ErrorState, LoadingState } from '@/components/states';

/** The wording of each event, per channel and language: the product's default until the organization writes its own. */
export function TemplatesTab() {
  const { t, i18n } = useTranslation('notifications');
  const types = useEventTypes();
  const templates = useTemplates();
  const [code, setCode] = useState<string>();
  const [channel, setChannel] = useState<Channel>('EMAIL');
  const [language, setLanguage] = useState<'en' | 'bn'>('en');

  if (types.isLoading || templates.isLoading) return <LoadingState />;
  if (types.isError || templates.isError || !types.data || !templates.data)
    return (
      <ErrorState
        title={t('templates.errorTitle')}
        onRetry={() => {
          void types.refetch();
          void templates.refetch();
        }}
      />
    );

  const event = types.data.find((e) => e.code === code) ?? types.data[0];
  if (!event) return null;
  const own = templates.data.results.find(
    (x) => x.event_type === event.code && x.channel === channel && x.language === language,
  );

  return (
    <div className="template-editor">
      <div className="filter-bar">
        <Select
          aria-label={t('rules.event')}
          value={event.code}
          onChange={setCode}
          style={{ minWidth: 240 }}
          options={types.data.map((e) => ({
            value: e.code,
            label: i18n.language === 'bn' ? e.name_bn : e.name_en,
          }))}
        />
        <Select<Channel>
          aria-label={t('templates.channel')}
          value={channel}
          onChange={setChannel}
          style={{ minWidth: 140 }}
          options={CHANNELS.map((c) => ({ value: c, label: t(`channel.${c}`) }))}
        />
        <Select<'en' | 'bn'>
          aria-label={t('templates.language')}
          value={language}
          onChange={setLanguage}
          style={{ minWidth: 140 }}
          options={[
            { value: 'en', label: 'English' },
            { value: 'bn', label: 'বাংলা' },
          ]}
        />
      </div>
      {/* a new key for every slot and every saved version, so the fields start from what is stored */}
      <Editor
        key={`${event.code}|${channel}|${language}|${own ? `${own.id}:${own.subject}:${own.body}` : 'default'}`}
        event={event}
        channel={channel}
        language={language}
        own={own}
      />
    </div>
  );
}

function Editor({
  event,
  channel,
  language,
  own,
}: {
  event: EventType;
  channel: Channel;
  language: 'en' | 'bn';
  own: Template | undefined;
}) {
  const { t } = useTranslation('notifications');
  const actions = useTemplateActions();
  const start = own ?? event.templates[language];
  const [subject, setSubject] = useState(start.subject);
  const [body, setBody] = useState(start.body);
  const [problem, setProblem] = useState<string | null>(null);
  const [preview, setPreview] = useState<{ subject: string; body: string } | null>(null);

  const fail = (error: unknown) =>
    setProblem(
      error instanceof ApiError && error.details[0] ? error.details[0].message : errorText(error),
    );
  const reset = () => {
    setProblem(null);
    setPreview(null);
  };

  const save = () => {
    reset();
    if (own) actions.update.mutate({ id: own.id, subject, body }, { onError: fail });
    else
      actions.create.mutate(
        { event_type: event.code, channel, language, subject, body },
        { onError: fail },
      );
  };

  return (
    <div className="stack">
      <div className="muted">
        {own ? t('templates.own') : t('templates.default')} · {t('templates.variables')}:{' '}
        <span className="mono">{event.variables.map((v) => `{{ ${v} }}`).join('  ')}</span>
      </div>
      <label className="field">
        <span>{t('templates.subject')}</span>
        <Input value={subject} maxLength={300} onChange={(e) => setSubject(e.target.value)} />
      </label>
      <label className="field">
        <span>{t('templates.body')}</span>
        <Input.TextArea
          value={body}
          autoSize={{ minRows: 5 }}
          maxLength={10000}
          onChange={(e) => setBody(e.target.value)}
        />
      </label>
      {problem && <Alert type="error" showIcon title={problem} />}
      {preview && (
        <Alert
          type="info"
          title={preview.subject}
          description={<span className="preline">{preview.body}</span>}
          data-testid="template-preview"
        />
      )}
      <Space wrap>
        <Button
          loading={actions.preview.isPending}
          onClick={() => {
            reset();
            actions.preview.mutate(
              { event_type: event.code, subject, body },
              { onSuccess: setPreview, onError: fail },
            );
          }}
        >
          {t('templates.preview')}
        </Button>
        {own && (
          <Button
            loading={actions.restore.isPending}
            onClick={() => actions.restore.mutate(own.id)}
          >
            {t('templates.restore')}
          </Button>
        )}
        <Button
          type="primary"
          loading={actions.create.isPending || actions.update.isPending}
          onClick={save}
        >
          {t('save', { ns: 'common' })}
        </Button>
      </Space>
    </div>
  );
}
