import { Button, Input } from 'antd';
import { useState } from 'react';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';

/** Search box + page-specific filters + reset, wrapping on small screens. */
export function FilterBar({
  search,
  onSearch,
  onReset,
  children,
  searchLabel,
}: {
  search: string;
  onSearch: (value: string) => void;
  onReset: () => void;
  children?: ReactNode;
  searchLabel?: string;
}) {
  const { t } = useTranslation();
  // what is typed, until Enter; a search set from outside (reset, a saved filter) replaces it
  const [text, setText] = useState(search);
  const [applied, setApplied] = useState(search);
  if (search !== applied) {
    setApplied(search);
    setText(search);
  }
  return (
    <div className="filter-bar" role="search">
      <Input.Search
        allowClear
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder={searchLabel ?? t('table.search')}
        aria-label={searchLabel ?? t('table.search')}
        onSearch={onSearch}
        style={{ maxWidth: 320 }}
      />
      {children}
      <Button onClick={onReset}>{t('table.resetFilters')}</Button>
    </div>
  );
}
