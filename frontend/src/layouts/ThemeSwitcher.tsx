import { Button, Input, Modal } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { localizeDigits } from '@/i18n/digits';
import { contrastRatio, isAcceptableBrand, normalizeHex } from '@/theme/contrast';
import { SWATCH, THEMES, THEME_IDS } from '@/theme/tokens';
import { useTheme } from '@/theme/ThemeProvider';

/** Pinned at the bottom of the sidebar (docs/mockup/README.md). */
export function ThemeSwitcher() {
  const { t, i18n } = useTranslation();
  const { themeId, setThemeId, brand, setBrand, tokens } = useTheme();
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState(brand ?? tokens.primary);

  const hex = normalizeHex(draft);
  const ratio = hex ? contrastRatio(hex) : 0;
  const ratioText = localizeDigits(ratio.toFixed(2), i18n.language);
  const valid = hex !== null && isAcceptableBrand(hex);

  return (
    <div className="theme-box">
      <div className="label">{t('theme.label')}</div>
      <div className="swatches" role="group" aria-label={t('theme.label')}>
        {THEME_IDS.map((id) => (
          <button
            key={id}
            type="button"
            className="swatch"
            aria-pressed={id === themeId}
            data-theme-id={id}
            onClick={() => setThemeId(id)}
          >
            <i style={{ background: SWATCH[id] }} />
            {t(`theme.${id}`)}
          </button>
        ))}
      </div>
      <button type="button" className="customize" onClick={() => setOpen(true)}>
        {t('theme.customize')}
      </button>
      <Modal
        open={open}
        title={t('customize.title')}
        onCancel={() => setOpen(false)}
        footer={[
          <Button
            key="reset"
            onClick={() => {
              setBrand(null);
              setDraft(tokens.primary);
              setOpen(false);
            }}
          >
            {t('customize.reset')}
          </Button>,
          <Button
            key="save"
            type="primary"
            disabled={!valid}
            onClick={() => {
              if (setBrand(draft)) setOpen(false);
            }}
          >
            {t('save')}
          </Button>,
        ]}
      >
        <label htmlFor="brand-colour">{t('customize.primary')}</label>
        <div className="brand-row">
          <input
            id="brand-colour"
            type="color"
            value={hex ?? THEMES.classic.primary.toLowerCase()}
            onChange={(e) => setDraft(e.target.value)}
            aria-label={t('customize.primary')}
          />
          <Input
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            maxLength={7}
            aria-label={t('customize.primary')}
          />
        </div>
        <p className={valid ? 'muted' : 'danger-text'} role="status">
          {valid
            ? t('customize.ratio', { ratio: ratioText })
            : t('customize.invalid', { ratio: ratioText })}
        </p>
        <p className="muted">{t('customize.hint')}</p>
      </Modal>
    </div>
  );
}
