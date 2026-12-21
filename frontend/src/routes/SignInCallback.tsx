import { Spin } from 'antd';
import { useEffect, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';
import { useAuth } from '@/auth/AuthProvider';

/** Landing page of the Keycloak redirect: exchanges the code (PKCE) and returns to the page the user wanted. */
export function Component() {
  const { t } = useTranslation();
  const { completeSignIn } = useAuth();
  const navigate = useNavigate();
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return; // React StrictMode runs effects twice; the code may be used only once
    started.current = true;
    completeSignIn()
      .then((returnTo) => navigate(returnTo, { replace: true }))
      .catch(() => navigate('/', { replace: true }));
  }, [completeSignIn, navigate]);

  return (
    <div className="center-screen" role="status" aria-live="polite">
      <Spin size="large" />
      <p className="muted">{t('auth.completing')}</p>
    </div>
  );
}
