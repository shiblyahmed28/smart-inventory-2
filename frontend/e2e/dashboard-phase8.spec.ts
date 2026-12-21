import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';
import { demoCredentials } from './demo-users';

async function signInAs(page: Page, username: string) {
  const { user, password } = demoCredentials(username);
  await page.goto('/');
  await page.waitForURL(/\/auth\/realms\/smart-inventory\//);
  await page.locator('#username').fill(user);
  await page.locator('#password').fill(password);
  await page.locator('#kc-login').click();
  await expect(page.getByRole('complementary')).toBeVisible();
}

const card = (page: Page, code: string) => page.locator(`[data-widget="${code}"]`);
const overflow = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

test.describe.configure({ mode: 'serial' });

test('the supervisor sees the numbers of their scope and no money', async ({ page }) => {
  await signInAs(page, 'sumi');
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible();
  await expect(page.getByText(/in your scope: WH-A .*WH-B /)).toBeVisible();
  await expect(card(page, 'warehouses').locator('.kpi-value')).toHaveText('2');
  await expect(card(page, 'receipts_issues_trend').locator('svg')).toBeVisible();
  await expect(card(page, 'stock_value')).toHaveCount(0);
  await expect(page.getByText('WH-C')).toHaveCount(0);
});

test('a changed layout is kept for the person, and the default comes back', async ({ page }) => {
  await signInAs(page, 'sumi');
  // an earlier run may have left a layout behind
  await page.getByRole('button', { name: 'Edit layout' }).click();
  await page.getByRole('button', { name: 'Use the default' }).click();
  await expect(card(page, 'near_expiry')).toBeVisible();
  await page.getByRole('button', { name: 'Edit layout' }).click();
  await page.getByRole('button', { name: 'Hide Expiring soon' }).click();

  // drag the recent activity card by its title onto the first row
  const from = await card(page, 'items_in_stock').boundingBox();
  const handle = card(page, 'low_stock_count').locator('.widget-title');
  const grip = await handle.boundingBox();
  await page.mouse.move(grip!.x + 10, grip!.y + 8);
  await page.mouse.down();
  await page.mouse.move(from!.x + 10, from!.y + 8, { steps: 12 });
  await page.mouse.up();
  await page.getByRole('button', { name: 'Save layout' }).click();
  await expect(page.getByText('Layout saved.')).toBeVisible();

  await page.reload();
  await expect(card(page, 'items_in_stock')).toBeVisible();
  await expect(card(page, 'near_expiry')).toHaveCount(0);
  const moved = await card(page, 'low_stock_count').boundingBox();
  const other = await card(page, 'items_in_stock').boundingBox();
  // it took the first place, and what was there made room below
  expect(moved!.x).toBeLessThanOrEqual(other!.x);
  expect(moved!.y).toBeLessThan(other!.y);

  await page.getByRole('button', { name: 'Edit layout' }).click();
  await page.getByRole('button', { name: 'Use the default' }).click();
  await expect(card(page, 'near_expiry')).toBeVisible();
});

test('management in four themes, two languages and at 360 px', async ({ page }) => {
  await signInAs(page, 'mgmt');
  await page.locator('.ant-segmented').getByText('Management').click();
  await expect(card(page, 'stock_value').locator('.kpi-value')).toContainText('৳');
  await expect(card(page, 'value_trend').locator('svg')).toBeVisible();
  for (const theme of ['Classic', 'Light', 'Dark', 'Green']) {
    await page.getByRole('button', { name: theme, exact: true }).click();
    await expect(card(page, 'stock_by_warehouse').locator('svg')).toBeVisible();
    await page.screenshot({ path: `test-results/dashboard-${theme}.png`, fullPage: true });
  }
  await page.getByRole('button', { name: 'Classic', exact: true }).click();
  await page.getByRole('button', { name: 'বাং', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'ড্যাশবোর্ড' })).toBeVisible();
  await page.setViewportSize({ width: 360, height: 740 });
  // the sidebar slides away before anything is measured or photographed
  await expect(page.getByRole('complementary')).not.toBeInViewport();
  await expect.poll(() => overflow(page)).toBeLessThanOrEqual(0);
  await page.screenshot({ path: 'test-results/dashboard-360-bn.png', fullPage: true });
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.getByRole('button', { name: 'EN', exact: true }).click();
});

test('a person without a dashboard is told so', async ({ page }) => {
  await signInAs(page, 'guard');
  await expect(page.getByText('No dashboard is open to you.')).toBeVisible();
});
