import { Button, Result } from 'antd';
import { useTranslation } from 'react-i18next';
import { useRouteError } from 'react-router';

export function ErrorPage() {
  const { t } = useTranslation();
  const error = useRouteError();
  if (error) console.error(error);
  return (
    <div className="center-screen">
      <Result
        status="500"
        title={t('error.title')}
        subTitle={t('error.text')}
        extra={[
          <Button key="retry" onClick={() => window.location.reload()}>
            {t('retry')}
          </Button>,
          <Button key="home" type="primary" href="/">
            {t('notFound.back')}
          </Button>,
        ]}
      />
    </div>
  );
}
