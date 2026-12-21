import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';

interface Props {
  title: string;
  note?: string;
  actions?: ReactNode;
}

/** Breadcrumb, title, one-line context note and actions on the right (docs/mockup/README.md layout rules). */
export function PageHead({ title, note, actions }: Props) {
  const { t } = useTranslation();
  return (
    <div className="page-head">
      <div>
        <div className="crumbs">{t('home')}</div>
        <h1>{title}</h1>
        {note && <div className="muted">{note}</div>}
      </div>
      {actions && <div className="actions">{actions}</div>}
    </div>
  );
}
