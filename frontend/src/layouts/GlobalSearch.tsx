import { AutoComplete, Input } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';
import { MIN_SEARCH, useSearch } from '@/api/search';
import type { SearchHit } from '@/api/search';
import { useDebounced } from '@/components/useDebounced';
import { Icon } from './icons';

/** The header search: a few of each kind. Arrows move, Enter opens, Escape closes (antd's combobox). */
export function GlobalSearch() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const [term, setTerm] = useState('');
  const [open, setOpen] = useState(false); // the box on a phone
  const asked = useDebounced(term.trim());
  const result = useSearch(asked);
  const groups = result.data?.groups ?? [];
  const nameOf = (hit: SearchHit) => (i18n.language === 'bn' && hit.name_bn) || hit.name_en;

  const options = groups.map((g) => ({
    label: t(`search.types.${g.type}`),
    options: g.results.map((hit) => ({
      value: hit.path,
      label: (
        <span className="search-hit">
          <span className="mono">{hit.code}</span>
          <span>{nameOf(hit)}</span>
          {hit.note && <span className="muted">{hit.note}</span>}
        </span>
      ),
    })),
  }));
  const nothing =
    asked.length < MIN_SEARCH
      ? null
      : result.isError
        ? t('search.error')
        : result.isFetching
          ? t('loading')
          : t('search.none');

  return (
    <>
      <button
        type="button"
        className="icon-btn search-toggle"
        aria-label={t('shell.search')}
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        <Icon name="search" />
      </button>
      <div className={open ? 'search open' : 'search'}>
        <AutoComplete
          value={term}
          options={options}
          filterOption={false}
          defaultActiveFirstOption
          notFoundContent={nothing}
          popupMatchSelectWidth={false}
          onSearch={setTerm}
          onSelect={(path: string) => {
            setTerm('');
            setOpen(false);
            void navigate(path);
          }}
        >
          <Input
            type="search"
            prefix={<Icon name="search" />}
            placeholder={t('shell.searchPlaceholder')}
            aria-label={t('shell.search')}
            maxLength={80}
          />
        </AutoComplete>
      </div>
    </>
  );
}
