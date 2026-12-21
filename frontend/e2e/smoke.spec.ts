import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';
import { demoCredentials } from './demo-users';

const { user: USER, password: PASSWORD } = demoCredentials('orgadmin');
const THEMES = [
  { id: 'classic', label: 'Classic', primary: '#1f4e79' },
  { id: 'light', label: 'Light', primary: '#1677ff' },
  { id: 'dark', label: 'Dark', primary: '#4096ff' },
  { id: 'green', label: 'Green', primary: '#2e7d32' },
] as const;

const cssVar = (page: Page, name: string) =>
  page.evaluate(
    (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim().toLowerCase(),
    name,
  );

// Tokens live in memory only, so a reload goes through Keycloak (SSO cookie) and comes back signed in.
async function reloadApp(page: Page) {
  await page.reload();
  await expect(page.getByRole('complementary')).toBeVisible();
}

async function signIn(page: Page) {
  await page.goto('/');
  await page.waitForURL(/\/auth\/realms\/smart-inventory\//);
  await page.locator('#username').fill(USER);
  await page.locator('#password').fill(PASSWORD);
  await page.locator('#kc-login').click();
  await expect(page.getByRole('complementary')).toBeVisible();
}

test.describe('app shell', () => {
  test('login, shell, themes, language, storage, fonts, 360px, logout', async ({ page }, info) => {
    const base = new URL(info.project.use.baseURL ?? 'http://localhost:8080');
    const requested: { url: string; type: string }[] = [];
    page.on('request', (r) => requested.push({ url: r.url(), type: r.resourceType() }));

    // --- login through Keycloak (Authorization Code + PKCE) and land in the shell
    await signIn(page);
    await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible();
    await expect(page.locator('[data-widget="items_in_stock"]')).toBeVisible();
    await expect(page.getByTestId('user-menu')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Menu' })).toBeHidden(); // desktop: sidebar always shown

    // --- theme switcher is pinned at the bottom of the sidebar; all four themes change the CSS variables
    const sidebar = page.getByRole('complementary');
    const box = await sidebar.boundingBox();
    const switcher = await page.locator('.theme-box').boundingBox();
    expect(
      box && switcher && Math.abs(box.y + box.height - (switcher.y + switcher.height)) < 2,
    ).toBe(true);
    const backgrounds = new Set<string>();
    for (const theme of THEMES) {
      await page.getByRole('button', { name: theme.label, exact: true }).click();
      await expect(page.locator('html')).toHaveAttribute('data-theme', theme.id);
      expect(await cssVar(page, '--color-primary')).toBe(theme.primary);
      backgrounds.add(await cssVar(page, '--color-bg'));
      await page.screenshot({ path: `test-results/shell-${theme.id}-en.png`, fullPage: true });
    }
    expect(backgrounds.size).toBe(4); // each theme has its own page background
    await page.getByRole('button', { name: 'Dark', exact: true }).click();
    await reloadApp(page);
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark'); // survives reload
    expect(await cssVar(page, '--color-bg')).toBe('#121417');
    await page.getByRole('button', { name: 'Classic', exact: true }).click();

    // --- language toggle changes the visible strings (and survives reload)
    await page.getByRole('button', { name: 'বাং', exact: true }).click();
    await expect(page.getByRole('link', { name: /ড্যাশবোর্ড/ })).toBeVisible();
    await expect(page.getByText('ইনভেন্টরি', { exact: true })).toBeVisible();
    await expect(page.locator('html')).toHaveAttribute('lang', 'bn');
    for (const theme of THEMES) {
      await page.locator(`[data-theme-id="${theme.id}"]`).click();
      await page.screenshot({ path: `test-results/shell-${theme.id}-bn.png`, fullPage: true });
    }
    await page.locator('[data-theme-id="classic"]').click();
    await reloadApp(page);
    await expect(page.getByText('ইনভেন্টরি', { exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'EN', exact: true }).click();
    await expect(page.getByText('Inventory', { exact: true })).toBeVisible();

    // --- tokens are never in localStorage / sessionStorage
    const stored = await page.evaluate(() =>
      JSON.stringify({ ...localStorage, ...sessionStorage }),
    );
    expect(stored).not.toMatch(/access_token|id_token|refresh_token|eyJ[A-Za-z0-9_-]{10,}\./);
    expect(
      await page.evaluate(() => Object.keys(localStorage).some((k) => k.startsWith('oidc.user'))),
    ).toBe(false);
    expect(
      await page.evaluate(() => Object.keys(sessionStorage).some((k) => k.startsWith('oidc.user'))),
    ).toBe(false);

    // --- no network fonts: every request stays on our origin, fonts come from /fonts/
    await page.evaluate(() => document.fonts.ready);
    const outside = requested.filter(
      (r) => new URL(r.url).origin !== base.origin && !r.url.startsWith('data:'),
    );
    expect(outside, 'requests to other origins').toEqual([]);
    // The app's own fonts come from /fonts/ (bundled); Keycloak's login page serves its own from /auth/resources/.
    const fonts = requested.filter((r) => r.type === 'font').map((r) => new URL(r.url).pathname);
    expect(fonts.some((p) => p.startsWith('/fonts/'))).toBe(true);
    for (const p of fonts) expect(p).toMatch(/^\/(fonts|auth\/resources)\//);

    // --- usable at 360 px: menu button, drawer, no horizontal scroll
    await page.setViewportSize({ width: 360, height: 740 });
    await expect(page.getByRole('button', { name: 'Menu' })).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    ).toBe(true);
    await page.getByRole('button', { name: 'Menu' }).click();
    await expect(page.getByRole('link', { name: 'Dashboard' })).toBeInViewport();
    await page.waitForTimeout(400); // let the drawer finish sliding in before the screenshot
    await page.screenshot({ path: 'test-results/shell-360-menu.png' });
    await page.getByRole('link', { name: 'Dashboard' }).click();
    await page.setViewportSize({ width: 1280, height: 800 });

    // --- logout through Keycloak end-session, then the app asks to sign in again
    await page.getByTestId('user-menu').click();
    await page.getByText('Sign out').click();
    await page.waitForURL(/\/auth\/realms\/smart-inventory\//);
    await expect(page.locator('#username')).toBeVisible();
    await page.goto('/');
    await page.waitForURL(/\/auth\/realms\/smart-inventory\//);
    await expect(page.locator('#username')).toBeVisible();
  });

  test('unknown path shows the 404 page inside the shell', async ({ page }) => {
    await signIn(page);
    await page.goto('/no/such/page');
    await expect(page.getByText('Page not found')).toBeVisible();
  });
});
