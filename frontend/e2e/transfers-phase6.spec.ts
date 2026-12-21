import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';
import { demoCredentials } from './demo-users';
import { postStock } from './stock-helpers';
import type { PostedStock } from './stock-helpers';

// Sub-phase 6.6: Abul sends 10 from WH-A to WH-B, Hossain receives 6, the 4 that are missing are written off.

async function signInAs(page: Page, username: string) {
  const { user, password } = demoCredentials(username);
  await page.goto('/');
  await page.waitForURL(/\/auth\/realms\/smart-inventory\//);
  await page.locator('#username').fill(user);
  await page.locator('#password').fill(password);
  await page.locator('#kc-login').click();
  await expect(page.getByRole('complementary')).toBeVisible();
  // the language is remembered per person; this spec reads English
  await page.getByRole('button', { name: 'EN', exact: true }).click();
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
}

test.use({ actionTimeout: 10_000 });

const overflow = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);

const option = (page: Page, text: string | RegExp) =>
  page.locator('.ant-select-dropdown:visible .ant-select-item-option', { hasText: text }).first();

async function pick(page: Page, label: string, text: string) {
  await page.getByLabel(label, { exact: true }).click();
  await option(page, text).click();
}

let stock: PostedStock;
let url = '';
test.beforeAll(() => {
  stock = postStock();
});
test.describe.configure({ mode: 'serial' });

test('a keeper of the source dispatches to a warehouse outside his own', async ({ page }) => {
  await signInAs(page, 'abul');
  await page.getByRole('complementary').getByRole('link', { name: 'Transfers' }).click();
  await page.getByRole('button', { name: 'New transfer' }).click();
  await pick(page, 'From warehouse', 'Central Store');
  await pick(page, 'To warehouse', 'WH-B');
  await page.getByLabel('Reference number').fill(`TRF-${stock.stamp}`);
  await page.getByLabel('Item', { exact: true }).fill(stock.bulk.sku);
  await option(page, stock.bulk.sku).click();
  await page.getByLabel('Location', { exact: true }).fill(stock.place);
  await page.locator('.ant-select-tree-title', { hasText: stock.place }).click();
  await page.getByRole('textbox', { name: 'Quantity' }).fill('10');
  await page.getByRole('button', { name: 'Dispatch' }).dblclick();
  await expect(page.getByRole('heading', { name: /^TRF-/ })).toBeVisible();
  await expect(page.getByText('On the road', { exact: true }).first()).toBeVisible();
  await expect(page.getByRole('button', { name: 'Receive' })).toHaveCount(0);
  url = new URL(page.url()).pathname;
});

test('a keeper of the destination receives a part', async ({ page }) => {
  await signInAs(page, 'hossain');
  await page.goto('/transfers/in-transit');
  await expect(page.getByRole('row').filter({ hasText: stock.bulk.sku })).toContainText('10');
  await page.goto(url);
  await page.getByRole('button', { name: 'Receive' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Quantity arrived').fill('6');
  await dialog.getByRole('button', { name: 'Record receipt' }).click();
  await expect(page.getByText('Partly received', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Settle shortage' })).toHaveCount(0);
});

test('the shortage is written off', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  await page.goto(url);
  await page.getByRole('button', { name: 'Settle shortage' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText(': 4');
  await dialog.getByRole('button', { name: 'Settle' }).click();
  await expect(page.getByText('Closed', { exact: true })).toBeVisible();
  await expect(page.getByText('Written off').first()).toBeVisible();
  await page.goto('/transfers/in-transit');
  await expect(page.getByRole('heading', { name: 'In transit' })).toBeVisible();
  await expect(page.getByRole('row').filter({ hasText: stock.bulk.sku })).toHaveCount(0);
});

test('Bangla, the four themes and a 360 px screen', async ({ page }) => {
  test.setTimeout(180_000);
  await signInAs(page, 'orgadmin');
  await page.goto(url);
  await page.getByRole('button', { name: 'বাং', exact: true }).click();
  await expect(page.getByText('সমাপ্ত', { exact: true })).toBeVisible();
  await page.screenshot({ path: 'test-results/transfer-bn.png', fullPage: true });
  await page.getByRole('button', { name: 'EN', exact: true }).click();
  for (const theme of ['classic', 'light', 'dark', 'green']) {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.locator(`[data-theme-id="${theme}"]`).click();
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
    await page.waitForTimeout(600); // the theme change is animated
    await page.screenshot({ path: `test-results/transfer-${theme}.png`, fullPage: true });
    await page.setViewportSize({ width: 360, height: 740 });
    for (const path of ['/transfers', '/transfers/new', '/transfers/in-transit', url]) {
      await page.goto(path);
      await expect(page.locator('h1')).toBeVisible();
      await expect
        .poll(() => overflow(page), { message: `${theme} ${path}` })
        .toBeLessThanOrEqual(0);
    }
    await page.screenshot({ path: `test-results/transfer-360-${theme}.png`, fullPage: true });
  }
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.locator('[data-theme-id="classic"]').click();
});
