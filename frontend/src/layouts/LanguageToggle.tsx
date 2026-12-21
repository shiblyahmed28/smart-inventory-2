import { useTranslation } from 'react-i18next';
import { setLanguage } from '@/i18n';

export function LanguageToggle() {
  const { t, i18n } = useTranslation();
  return (
    <div className="lang" role="group" aria-label={t('shell.language')}>
      <button
        type="button"
        aria-pressed={i18n.language === 'en'}
        onClick={() => setLanguage('en')}
        lang="en"
      >
        {t('lang.en')}
      </button>
      <button
        type="button"
        aria-pressed={i18n.language === 'bn'}
        onClick={() => setLanguage('bn')}
        lang="bn"
      >
        {t('lang.bn')}
      </button>
    </div>
  );
}
