import { useTranslation } from 'react-i18next';
import { PageHead } from '@/components/PageHead';
import { LoginsTable } from './LoginsTable';

export default function MyLoginsPage() {
  const { t } = useTranslation('audit');
  return (
    <>
      <PageHead title={t('logins.mineTitle')} note={t('logins.mineNote')} />
      <div className="card">
        <LoginsTable mode="mine" />
      </div>
    </>
  );
}
export { MyLoginsPage as Component };
