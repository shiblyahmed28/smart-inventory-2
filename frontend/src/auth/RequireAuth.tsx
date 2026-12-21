import { Alert, Button, Spin } from 'antd';
import { useEffect } from 'react';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { useLocation } from 'react-router';
import { useAuth } from './AuthProvider';

/** Route guard: signed-out visitors are sent to Keycloak and come back to the page they asked for. */
export function RequireAuth({ children }: { children: ReactNode }) {
  const { status, signIn } = useAuth();
  const location = useLocation();
  const { t } = useTranslation();

  useEffect(() => {
    if (status === 'unauthenticated') void signIn(location.pathname + location.search);
  }, [status, signIn, location.pathname, location.search]);

  if (status === 'authenticated') return <>{children}</>;
  if (status === 'error') {
    return (
      <div className="center-screen">
        <Alert
          type="error"
          showIcon
          title={t('auth.failedTitle')}
          description={t('auth.failedText')}
          action={
            <Button onClick={() => void signIn(location.pathname)}>{t('auth.signInAgain')}</Button>
          }
        />
      </div>
    );
  }
  return (
    <div className="center-screen" role="status" aria-live="polite">
      <Spin size="large" />
      <p className="muted">{status === 'loading' ? t('loading') : t('auth.redirecting')}</p>
    </div>
  );
}
