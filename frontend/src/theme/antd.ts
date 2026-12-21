import { theme as antdTheme } from 'antd';
import type { ThemeConfig } from 'antd';
import { FONT_MONO, FONT_SANS } from './tokens';
import type { ThemeId, ThemeTokens } from './tokens';

/** Maps our tokens to Ant Design 6 tokens (table in docs/mockup/README.md), CSS-variables mode. */
export function toAntdTheme(id: ThemeId, t: ThemeTokens): ThemeConfig {
  return {
    cssVar: { key: 'si' },
    hashed: false,
    algorithm: id === 'dark' ? antdTheme.darkAlgorithm : antdTheme.defaultAlgorithm,
    token: {
      colorPrimary: t.primary,
      colorPrimaryHover: t.primaryDark,
      colorPrimaryBg: t.primarySoft,
      colorSuccess: t.success,
      colorWarning: t.warning,
      colorError: t.danger,
      colorInfo: t.info,
      colorBgLayout: t.bg,
      colorBgContainer: t.surface,
      colorBgElevated: t.surface,
      colorText: t.text,
      colorTextSecondary: t.muted,
      colorBorder: t.border,
      colorSplit: t.border,
      fontFamily: FONT_SANS,
      fontFamilyCode: FONT_MONO,
      fontSize: 14,
      borderRadius: 6,
      borderRadiusLG: 8,
      controlHeight: 34,
      padding: 16,
      margin: 16,
    },
    components: {
      Layout: { siderBg: t.sidebarBg, headerBg: t.surface, bodyBg: t.bg },
      Menu: {
        darkItemBg: t.sidebarBg,
        darkItemColor: t.sidebarText,
        itemSelectedBg: t.sidebarActiveBg,
        darkItemSelectedBg: t.sidebarActiveBg,
      },
      Table: { headerBg: t.surface2 },
    },
  };
}
