import { useTranslation } from 'react-i18next';
import { PageHead } from '@/components/PageHead';
import { LoginsTable } from './LoginsTable';

export default function LoginHistoryPage() {
  const { t } = useTranslation('audit');
  return (
    <>
      <PageHead title={t('logins.title')} note={t('logins.note')} />
      <div className="card">
        <LoginsTable mode="admin" />
      </div>
    </>
  );
}
export { LoginHistoryPage as Component };
