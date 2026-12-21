import { useTranslation } from 'react-i18next';
import { PageHead } from '@/components/PageHead';
import { SessionsTable } from './SessionsTable';

export default function MySessionsPage() {
  const { t } = useTranslation('audit');
  return (
    <>
      <PageHead title={t('sessions.mineTitle')} note={t('sessions.mineNote')} />
      <div className="card">
        <SessionsTable mode="mine" />
      </div>
    </>
  );
}
export { MySessionsPage as Component };
