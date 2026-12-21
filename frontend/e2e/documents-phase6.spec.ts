import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';
import { demoCredentials } from './demo-users';
import { postStock } from './stock-helpers';
import type { PostedStock } from './stock-helpers';

// Sub-phase 6.4: the document screens. Receive 10, issue 4, return 2, inspect them, adjust 1 away: 7 available.
const PLACE = 'A-01-R1-S1';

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

async function fillLine(page: Page, sku: string, qty: string) {
  await pick(page, 'Warehouse', 'Central Store');
  await page.getByLabel('Item', { exact: true }).fill(sku);
  await option(page, sku).click();
  await page.getByLabel('Location', { exact: true }).fill(PLACE);
  await page.locator('.ant-select-tree-title', { hasText: PLACE }).click();
  await page.getByRole('textbox', { name: 'Quantity' }).fill(qty);
}

async function party(page: Page, label: string) {
  await page.getByLabel(label, { exact: true }).fill('rahim');
  await option(page, /Rahim/i).click();
}

const posted = (page: Page, prefix: string) =>
  expect(page.getByRole('heading', { name: new RegExp(`^${prefix}-`) })).toBeVisible();

let stock: PostedStock;
test.beforeAll(() => {
  stock = postStock();
});

test('receive, issue, return, inspect and adjust leave the expected stock', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  const sku = stock.bulk.sku;
  const reference = `E2E-${stock.stamp}`;

  await page
    .getByRole('complementary')
    .getByRole('link', { name: 'Stock in', exact: true })
    .click();
  await page.getByRole('button', { name: 'New stock in' }).click();
  await fillLine(page, sku, '10');
  await page.getByLabel('Unit cost').fill('20');
  await page.getByLabel('Reference number').fill(reference);
  // two clicks, one posting
  await page.getByRole('button', { name: 'Post', exact: true }).dblclick();
  await posted(page, 'RCV');
  await page.goto('/stock-in');
  await page.getByLabel('Search number, reference or purpose').fill(reference);
  await expect(page.getByRole('link', { name: /^RCV-/ })).toHaveCount(1);

  await page.goto('/stock-out/new');
  await fillLine(page, sku, '4');
  await party(page, 'Receiver');
  await expect(page.getByTestId('doc-available-1')).toContainText('10');
  await page.getByRole('button', { name: 'Post', exact: true }).click();
  await posted(page, 'ISS');

  await page.goto('/returns/new');
  await fillLine(page, sku, '2');
  await party(page, 'Returned by');
  await page.getByRole('button', { name: 'Post', exact: true }).click();
  await posted(page, 'RET');
  await page.getByRole('button', { name: 'Inspect' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Decision').click();
  await option(page, 'Available').click();
  await dialog.getByRole('button', { name: 'Record inspection' }).click();
  await expect(page.getByRole('button', { name: 'Inspect' })).toHaveCount(0);

  await page.goto('/adjustments/new');
  await pick(page, 'Add or remove', 'Remove');
  await fillLine(page, sku, '1');
  await pick(page, 'Reason', 'Count correction');
  await page.getByRole('button', { name: 'Save draft' }).click();
  await expect(page.getByRole('heading', { name: 'Adjustments: Draft' })).toBeVisible();
  await page.getByRole('button', { name: 'Post', exact: true }).click();
  await posted(page, 'ADJ');
  await page.getByRole('tab', { name: 'Movements' }).click();
  await expect(page.getByRole('table', { name: 'Movements' })).toContainText('-1');

  await page.goto('/stock');
  const search = page.getByPlaceholder('Search item, SKU or name');
  await search.fill(sku);
  await search.press('Enter');
  const row = page.getByRole('row').filter({ hasText: PLACE }).filter({ hasText: 'Available' });
  await expect(row).toHaveCount(1);
  await expect(row.getByRole('cell').nth(7)).toHaveText('7');
});

test('a posted document is reversed from its page', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  await page.goto('/stock-in/new');
  await fillLine(page, stock.bulk.sku, '1');
  await page.getByLabel('Unit cost').fill('20');
  await page.getByRole('button', { name: 'Post', exact: true }).click();
  await posted(page, 'RCV');
  const number = (await page.getByRole('heading', { name: /^RCV-/ }).innerText()).trim();
  await page.getByRole('button', { name: 'Reverse' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('textbox').first().fill('entered twice');
  await dialog.getByRole('textbox').last().fill(number);
  await dialog.getByRole('button', { name: 'Reverse' }).click();
  await expect(page.getByText('This document was reversed.', { exact: false })).toBeVisible();
});

test('Bangla, the four themes and a 360 px screen', async ({ page }) => {
  test.setTimeout(180_000);
  await signInAs(page, 'orgadmin');
  const paths = ['/stock-in', '/stock-out/new', '/adjustments/new', '/status-changes/new'];
  await page.goto('/returns');
  await page.getByRole('button', { name: 'বাং', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'ফেরত' })).toBeVisible();
  await page.getByRole('button', { name: 'নতুন ফেরত' }).click();
  await expect(page.getByRole('button', { name: 'পোস্ট করুন' })).toBeVisible();
  await page.screenshot({ path: 'test-results/documents-bn.png', fullPage: true });
  await page.getByRole('button', { name: 'EN', exact: true }).click();
  for (const theme of ['classic', 'light', 'dark', 'green']) {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.locator(`[data-theme-id="${theme}"]`).click();
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
    await page.waitForTimeout(600); // the theme change is animated
    await page.screenshot({ path: `test-results/documents-${theme}.png`, fullPage: true });
    await page.setViewportSize({ width: 360, height: 740 });
    for (const path of paths) {
      await page.goto(path);
      await expect(page.locator('h1')).toBeVisible();
      await expect
        .poll(() => overflow(page), { message: `${theme} ${path}` })
        .toBeLessThanOrEqual(0);
    }
    await page.screenshot({ path: `test-results/documents-360-${theme}.png`, fullPage: true });
  }
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.locator('[data-theme-id="classic"]').click();
});

test('a warehouse shows its stock, and a keeper has no adjustment screen', async ({ page }) => {
  await signInAs(page, 'abul');
  const menu = page.getByRole('complementary');
  await expect(menu.getByRole('link', { name: 'Stock in', exact: true })).toBeVisible();
  await expect(menu.getByRole('link', { name: 'Adjustments' })).toHaveCount(0);
  await page.goto('/warehouses');
  await page.getByRole('cell', { name: 'WH-A', exact: true }).click();
  await page.getByRole('tab', { name: 'Stock' }).click();
  await expect(page.getByRole('table', { name: 'Stock enquiry' })).toBeVisible();
});
