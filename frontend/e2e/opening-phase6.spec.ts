import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';
import { demoCredentials } from './demo-users';
import { postStock } from './stock-helpers';
import type { PostedStock } from './stock-helpers';

// Sub-phase 6.1: opening stock by hand and from a file. The items are new each run, so none has an opening yet.
const PLACE = 'A-01-R1-S1';

async function signInAs(page: Page, username: string) {
  const { user, password } = demoCredentials(username);
  await page.goto('/');
  await page.waitForURL(/\/auth\/realms\/smart-inventory\//);
  await page.locator('#username').fill(user);
  await page.locator('#password').fill(password);
  await page.locator('#kc-login').click();
  await expect(page.getByRole('complementary')).toBeVisible();
}

const overflow = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);

const option = (page: Page, text: string | RegExp) =>
  page.locator('.ant-select-dropdown:visible').getByText(text).first();

async function fillLine(page: Page, sku: string, qty: string, cost: string) {
  await page.getByLabel('Warehouse', { exact: true }).click();
  await option(page, 'Central Store').click();
  await page.getByLabel('Item', { exact: true }).fill(sku);
  await option(page, sku).click();
  await page.getByLabel('Location', { exact: true }).fill(PLACE);
  await page.locator('.ant-select-tree-title', { hasText: PLACE }).click();
  await page.getByRole('textbox', { name: 'Quantity' }).fill(qty);
  await page.getByLabel('Unit cost').fill(cost);
}

async function upload(page: Page, csv: string) {
  await page.locator('input[type=file]').setInputFiles({
    name: 'opening.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(csv, 'utf8'),
  });
  await page.getByRole('button', { name: 'Upload and check' }).click();
}

let stock: PostedStock;
test.beforeAll(() => {
  stock = postStock();
});

test('opening stock is posted once by hand', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  await page.getByRole('complementary').getByRole('link', { name: 'Opening stock' }).click();
  await expect(page.getByRole('heading', { name: 'Opening stock' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Post opening stock' })).toBeDisabled();
  await fillLine(page, stock.bulk.sku, '12', '7.5');
  await page.getByRole('button', { name: 'Post opening stock' }).click();
  await expect(page.getByRole('heading', { name: /OPN-/ })).toBeVisible();

  await page.goto('/opening-stock');
  await fillLine(page, stock.bulk.sku, '1', '7.5');
  await page.getByRole('button', { name: 'Post opening stock' }).click();
  await expect(page.getByRole('alert').first()).toContainText('already');

  await page.goto('/admin/setup');
  await expect(page.getByTestId('setup-openingStock')).toContainText('Done');
});

test('a file with a bad row is shown in the check and posts once when fixed', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  await page.goto('/opening-stock');
  await page.getByRole('link', { name: 'Import from Excel' }).click();
  await expect(page.getByRole('button', { name: 'Export the current data' })).toHaveCount(0);
  const head = 'warehouse,location,sku,qty,unit_cost,lot_no\n';
  await upload(page, `${head}WH-A,${PLACE},${stock.serialized.sku},1,,\n`);
  await expect(page.getByRole('table', { name: 'Rows of the file' })).toContainText('unit cost');
  await expect(page.getByRole('button', { name: 'Import now' })).toBeDisabled();

  await page.getByRole('button', { name: 'Start another import' }).click();
  await upload(page, `${head}WH-A,${PLACE},${stock.serialized.sku},1,25,\n`);
  await page.getByRole('button', { name: 'Import now' }).click();
  await expect(page.getByText('The import is finished.')).toBeVisible({ timeout: 30000 });
});

test('Bangla, the four themes and a 360 px screen', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  await page.goto('/opening-stock');
  await page.getByRole('button', { name: 'বাং', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'প্রারম্ভিক মজুদ' })).toBeVisible();
  await page.getByRole('button', { name: 'EN', exact: true }).click();
  for (const theme of ['classic', 'light', 'dark', 'green']) {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.locator(`[data-theme-id="${theme}"]`).click();
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
    await page.waitForTimeout(600); // the theme change is animated
    await page.screenshot({ path: `test-results/opening-${theme}.png`, fullPage: true });
    await page.setViewportSize({ width: 360, height: 740 });
    await page.goto('/opening-stock');
    await expect(page.locator('h1')).toBeVisible();
    await expect.poll(() => overflow(page), { message: theme }).toBeLessThanOrEqual(0);
    await page.screenshot({ path: `test-results/opening-360-${theme}.png`, fullPage: true });
  }
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.locator('[data-theme-id="classic"]').click();
});

test('a keeper has no opening stock screen', async ({ page }) => {
  await signInAs(page, 'hossain');
  await expect(
    page.getByRole('complementary').getByRole('link', { name: 'Opening stock' }),
  ).toHaveCount(0);
  await page.goto('/opening-stock');
  await expect(page.getByRole('button', { name: 'Post opening stock' })).toHaveCount(0);
});

test('a lot is entered with its dates, and a refusal shows on its line in Bangla', async ({
  page,
}) => {
  await signInAs(page, 'orgadmin');
  await page.goto('/opening-stock');
  await fillLine(page, stock.lot.sku, '3', '5');
  await page.getByLabel('Lot number').fill(`NEW-${stock.stamp}`);
  await page.getByLabel('Expires on').fill('2031-06-30');
  await page.getByRole('button', { name: 'Post opening stock' }).click();
  await expect(page.getByRole('heading', { name: /OPN-/ })).toBeVisible();
  await expect(page.getByText(`NEW-${stock.stamp}`).first()).toBeVisible();

  await page.goto('/opening-stock');
  await fillLine(page, stock.lot.sku, '1', '5');
  await page.getByLabel('Lot number').fill(`NEW-${stock.stamp}`);
  await page.getByRole('button', { name: 'বাং', exact: true }).click();
  await page.getByRole('button', { name: 'প্রারম্ভিক মজুদ পোস্ট করুন' }).click();
  await expect(page.getByRole('alert').last()).toContainText('আগেই পোস্ট করা হয়েছে');
  await page.screenshot({ path: 'test-results/opening-refused-bn.png', fullPage: true });
  await page.getByRole('button', { name: 'EN', exact: true }).click();
});
