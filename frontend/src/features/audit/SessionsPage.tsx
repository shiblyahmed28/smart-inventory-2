import { useTranslation } from 'react-i18next';
import { PageHead } from '@/components/PageHead';
import { SessionsTable } from './SessionsTable';

/** Who is signed in to the organization now, with force logout. */
export default function SessionsPage() {
  const { t } = useTranslation('audit');
  return (
    <>
      <PageHead title={t('sessions.title')} note={t('sessions.note')} />
      <div className="card">
        <SessionsTable mode="admin" />
      </div>
    </>
  );
}
export { SessionsPage as Component };
