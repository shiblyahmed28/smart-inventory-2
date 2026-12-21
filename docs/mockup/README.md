# Mockups and theme: Smart Inventory

**Main theme file:** `theme.html` — one self-contained HTML file (no CDN, no web fonts, works offline).
Open it in a browser; use the sidebar to move between screens, the theme switcher at the bottom of the sidebar,
and EN / বাং in the header. Every agent builds the UI to match it.

The real app uses **Ant Design 6** (CSS-variables mode). The mockup is plain HTML/CSS so any model can read it;
the table below says which antd token each value becomes. Put the four theme objects in
`frontend/src/theme/` and nowhere else. Agents add no new colours, fonts or UI libraries unless
`docs/DECISIONS.md` approves it.

## Design tokens (per theme)

| Token | Classic (default) | Light | Dark | Green | antd token / use |
|---|---|---|---|---|---|
| --color-primary | #1F4E79 | #1677FF | #4096FF | #2E7D32 | `colorPrimary` — buttons, active nav, links |
| --color-primary-dark | #163A5B | #0958D9 | #1677FF | #1B5E20 | hover/active of primary |
| --color-primary-soft | #E6EEF6 | #E6F0FF | #15263D | #E7F3E8 | `colorPrimaryBg` — selected rows, chips |
| --color-secondary | #C8102E | #13A8A8 | #36CFC9 | #C8102E | accents only (logo mark, highlights) |
| --color-bg | #F3F5F8 | #F5F7FA | #121417 | #F2F7F2 | `colorBgLayout` |
| --color-surface | #FFFFFF | #FFFFFF | #1C1F24 | #FFFFFF | `colorBgContainer` — cards, tables |
| --color-surface-2 | #F8FAFC | #FAFBFC | #23272E | #F7FBF7 | table header, inputs on grey |
| --color-text | #1B2430 | #1F2329 | #E6E9EE | #1C2A1E | `colorText` |
| --color-muted | #5B6878 | #646A73 | #9AA3AF | #5A6B5C | `colorTextSecondary` |
| --color-border | #DDE3EA | #E4E7EC | #2F353D | #D8E5D9 | `colorBorder` / `colorSplit` |
| --color-sidebar-bg | #0F2740 | #FFFFFF | #0B0D10 | #123A1A | `Layout.siderBg`, `Menu.darkItemBg` |
| --color-sidebar-text | #C9D6E3 | #3D4450 | #AEB6C2 | #C7DCC9 | menu item text |
| --color-sidebar-active-bg | #1F4E79 | #E6F0FF | #1F3A5F | #2E7D32 | `Menu.itemSelectedBg` |
| --color-success / warning / danger / info | #2E7D32 / #B26A00 / #C62828 / #1565C0 | same | #5BB974 / #E3A33B / #F07171 / #69A7F5 | same as Classic | `colorSuccess` / `colorWarning` / `colorError` / `colorInfo` |
| --chart-1 … 5 | #1F4E79 #3B8EA5 #C99A2E #8C5A9E #5B8C3A | #1677FF #13A8A8 #FAAD14 #722ED1 #52C41A | #4096FF #36CFC9 #E3B341 #B37FEB #73D13D | #2E7D32 #00838F #C99A2E #6D4C9F #8D6E63 | chart series, in this order, same meaning in every chart |

Shared tokens (all themes):

| Token | Value | antd token |
|---|---|---|
| --font-sans | "Inter", "Segoe UI", "Noto Sans", **"Noto Sans Bengali"**, system-ui, sans-serif | `fontFamily` (fonts bundled locally in `frontend/public/fonts/`) |
| --font-mono | "JetBrains Mono", Consolas, monospace | codes: SKU, OID, location codes |
| font size | 14px body, 20px page title, 16px card title, 12px table header/hints | `fontSize: 14` |
| --radius | 8px (cards) / 6px (inputs, buttons, tags) | `borderRadiusLG: 8`, `borderRadius: 6` |
| --spacing-unit | 8px; page padding 20px (12px on mobile); card padding 16px | `padding: 16`, `margin: 16` |
| control height | 34px desktop; 44px on scan screens | `controlHeight: 34` |
| sidebar width | 240px; header 56px | `Layout.siderWidth`, `Layout.headerHeight` |

Organization brand colour (Master Settings › Branding) replaces `--color-primary` in every theme only if its
contrast against white is ≥ 4.5:1. Users can also change primary/background/text in "Customize colours…";
the same contrast rule applies.

## Mapping notes (as built in 0.4)

- Tokens live in `frontend/src/theme/tokens.ts`; `ThemeProvider` writes them as CSS variables named exactly as in the mockup
  (`--color-primary`, `--color-sidebar-active-bg`, `--chart-1` ...) and as `data-theme` on `<html>`; `antd.ts` maps them to Ant Design 6 tokens.
- Tokens the mockup CSS has but the table above omits are kept as in `theme.html`: `--color-sidebar-active` (text on the active menu item),
  `--color-success/warning/danger/info-soft`. Light, Dark and Green override only what `theme.html` overrides; the rest cascades from Classic.
- Mapping choices beyond the table: `colorPrimaryHover` = `--color-primary-dark`; `colorBgElevated` = `--color-surface`; `colorSplit` = `--color-border`;
  `Table.headerBg` = `--color-surface-2`; Dark uses antd's dark algorithm with these tokens on top.
- **Known deviation:** Light's primary `#1677FF` has a contrast of about 3.98:1 on white (below 4.5:1). It is kept because it is the mockup value
  (Ant Design's blue). The 4.5:1 rule is enforced for brand and user colours (`contrast.ts`), not for the built-in themes.
- A brand colour replaces the primary and the active menu background in Classic, Light and Green; Dark keeps its own primary (light-on-dark).
- Fonts: Inter (variable, latin + latin-ext) and Noto Sans Bengali (400/500/600/700) are bundled in `frontend/public/fonts/` (SIL OFL). JetBrains Mono is listed
  in `--font-mono` but not bundled yet; the stack falls back to Consolas / system monospace until a screen needs codes (SKU, OID).
- The mockup's `#login` screen is the Keycloak `spectrum` theme (0.3), so the React app has no login page: signed-out visitors are redirected to Keycloak.

## Layout rules

- **Shell:** fixed left sidebar (grouped menu, filtered by permission), **theme switcher pinned at the bottom of
  the sidebar**; header with menu button (mobile), organization switcher, global search, EN/বাং toggle,
  notification bell with count, user name + role and scope.
- **Page head:** breadcrumb, title (+ status badge for documents), one-line scope/context note, actions on the
  right (primary action last and filled).
- **Tables:** header row on `--color-surface-2`, numbers right-aligned with tabular digits, status as badges,
  row actions in the last column, totals in `tfoot`, pager under the table. Server-side paging/filtering.
- **Forms:** three columns on desktop, two at ≤ 1100px, one on mobile; required fields marked with red `*`;
  document lines in an editable grid with a scan box above it; show available qty and base qty beside quantity.
- **Status badges:** success = OK/Approved/Active, warning = Low/Pending/Maintenance, danger = Rejected/Not
  found/over limit, info = Lot/informational, primary = Serialized/selected, muted = Draft/System.
- **Scan screens:** mobile-first, 44px controls, always-focused scan input, four counters
  (Scanned · Valid · Already issued · Not found), result list with ✓ / ! / ✕, sticky action bar.
- **Scope is always visible:** dashboards and reports say which warehouses are included and that others are
  not (e.g. "WH-C is outside your scope").
- **Language:** every static label has bn/en; data shows `name_bn` in Bangla mode when present; Bangla digits
  for display in Bangla mode (setting). Money: `৳` with Bangladeshi grouping (`18,47,350.00`), `Cr`/`Lakh` on KPIs.
- **Dates:** `DD-MM-YYYY`, times 24h, Asia/Dhaka.

## Screens in the mockup

| Route in theme.html | Screen | Pattern it defines | Status |
|---|---|---|---|
| `#login` | Sign in + verification code (styled for the Keycloak login theme) | auth pages | ☑ |
| `#dashboard` | Operational dashboard, scope note, KPIs, trend chart, low stock, activity | dashboard | ☑ |
| `#stock` | Stock enquiry with filters, saved filter, totals, export | list page | ☑ |
| `#item` | Item detail with tabs, locked fields notice, custom fields | detail page | ☑ |
| `#issue` | New stock out: header form, scan box, editable lines, custody warning | document form | ☑ |
| `#scan` | Mass stock out on a phone | scan screen | ☑ |
| `#requisition` | Requisition approval with entitlement badges and approval timeline | workflow detail | ☑ |
| `#warehouse` | Location tree with capacity, team derived from role assignments | tree + detail | ☑ |
| `#reports` | Report runner: combined mode, column chooser, scope footnote | report page | ☑ |
| `#settings` | Master Settings with inherited level shown, write-only secret | settings page | ☑ |
| `#roles` | Role editor with grouped permissions, sensitive flags, scoped assignments | admin editor | ☑ |

Screens not drawn here (transfers, GRN, physical audit, gate pass, etc.) reuse these patterns.
Demo names and numbers in the mockup are illustrative; real demo data comes from `seed_demo`.

## Images

Logo and other images go in `docs/images/` (the mockup uses an "SI" placeholder mark).
