import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { demoCredentials } from './demo-users';
import { postStock } from './stock-helpers';
import type { PostedStock } from './stock-helpers';

// Sub-phase 7.1: templates, preview, and printing from the item list and the print history.

async function signInAs(page: Page, username: string) {
  const { user, password } = demoCredentials(username);
  await page.goto('/');
  await page.waitForURL(/\/auth\/realms\/smart-inventory\//);
  await page.locator('#username').fill(user);
  await page.locator('#password').fill(password);
  await page.locator('#kc-login').click();
  await expect(page.getByRole('complementary')).toBeVisible();
  await page.getByRole('button', { name: 'EN', exact: true }).click();
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
}

test.use({ actionTimeout: 10_000 });

const overflow = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);

let stock: PostedStock;
test.beforeAll(() => {
  stock = postStock({});
});

test('print item labels as PDF and ZPL, and see them in the history', async ({ page }) => {
  test.setTimeout(180_000);
  await signInAs(page, 'nazrul');
  await page.goto('/items');
  await page.getByPlaceholder(/Search SKU/).fill(stock.bulk.sku);
  await page.keyboard.press('Enter');
  const row = page.getByRole('row').filter({ hasText: stock.bulk.sku });
  await row.getByRole('checkbox').check();

  for (const [format, start] of [
    ['PDF', '%PDF'],
    ['ZPL', '^XA'],
  ] as const) {
    await page.getByRole('button', { name: 'Print labels (1)' }).click();
    const dialog = page.getByRole('dialog');
    if (format === 'ZPL') {
      await dialog.getByLabel('Format').click();
      await page.getByTitle('ZPL').click();
    }
    const download = page.waitForEvent('download');
    await dialog.getByRole('button', { name: 'Download' }).click();
    const file = await (await download).path();
    expect(readFileSync(file).subarray(0, start.length).toString()).toBe(start);
    await expect(dialog).toBeHidden();
  }

  await page.getByRole('complementary').getByRole('link', { name: 'Labels' }).click();
  await page.getByRole('tab', { name: 'Print history' }).click();
  await expect(page.getByRole('row').filter({ hasText: 'ZPL' }).first()).toBeVisible();
});

test('templates and preview in Bangla, the four themes and at 360 px', async ({ page }) => {
  test.setTimeout(180_000);
  await signInAs(page, 'orgadmin');
  await page.goto('/labels');
  const small = page.getByRole('row').filter({ hasText: 'SMALL' });
  await small.getByRole('button', { name: 'Edit' }).click();
  const preview = page.frameLocator('iframe[title="Preview"]');
  await expect(preview.getByText('Sample item').first()).toBeVisible();
  await page.screenshot({ path: 'test-results/labels-editor.png' });
  await page.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click();

  await page.getByRole('button', { name: 'বাং', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'লেবেল' })).toBeVisible();
  for (const theme of ['classic', 'light', 'dark', 'green']) {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.locator(`[data-theme-id="${theme}"]`).click();
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
    await page.setViewportSize({ width: 360, height: 760 });
    await expect.poll(() => overflow(page), { message: theme }).toBeLessThanOrEqual(0);
    await page.waitForTimeout(400); // the sidebar slides away
    await page.screenshot({ path: `test-results/labels-${theme}.png` });
  }
  await page.screenshot({ path: 'test-results/labels-360.png', fullPage: true });
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.locator('[data-theme-id="classic"]').click();
  await page.getByRole('button', { name: 'EN', exact: true }).click();
});
