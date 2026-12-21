import { Button, Result } from 'antd';
import { useTranslation } from 'react-i18next';
import { Link, Outlet } from 'react-router';
import { useMe } from '@/api/me';
import { useCan } from '@/auth/useCan';
import { LoadingState } from '@/components/states';

/** Route guard: shows "not allowed" when the user holds none of the permissions. Convenience only; the API refuses anyway. */
export function RequirePermission({ anyOf }: { anyOf: string[] }) {
  const { t } = useTranslation();
  const me = useMe();
  const can = useCan();
  if (me.isLoading) return <LoadingState />;
  if (me.data && !anyOf.some((code) => can(code))) {
    return (
      <Result
        status="403"
        title={t('forbidden.title')}
        subTitle={t('forbidden.text')}
        extra={
          <Link to="/">
            <Button type="primary">{t('notFound.back')}</Button>
          </Link>
        }
      />
    );
  }
  return <Outlet />;
}
