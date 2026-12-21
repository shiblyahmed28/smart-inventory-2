import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';
import { demoCredentials } from './demo-users';
import { postStock } from './stock-helpers';
import type { PostedStock } from './stock-helpers';

// Sub-phase 7.3: an item that has to be scanned is refused when typed and accepted when scanned. The rule is set on
// an item made for this run only, so no other spec meets it.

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
test.describe.configure({ mode: 'serial' });

const overflow = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);

const option = (page: Page, text: string) =>
  page.locator('.ant-select-dropdown:visible .ant-select-item-option', { hasText: text }).first();

async function pick(page: Page, label: string, text: string) {
  await page.getByLabel(label, { exact: true }).click();
  await option(page, text).click();
}

let stock: PostedStock;
test.beforeAll(() => {
  stock = postStock({});
});

test('a required item cannot be posted until it is scanned', async ({ page }) => {
  const sku = stock.bulk.sku;
  await signInAs(page, 'orgadmin');
  await page.getByRole('complementary').getByRole('link', { name: 'Identification' }).click();
  await page.getByLabel('Level', { exact: true }).click();
  await page.locator('.ant-select-dropdown:visible').getByTitle('Item', { exact: true }).click();
  await page.getByLabel('Which one', { exact: true }).fill(sku);
  await option(page, sku).click();
  await page.getByRole('button', { name: 'Add rule' }).click();
  await expect(page.getByRole('row', { name: new RegExp(sku) })).toContainText('Required');

  await page.setViewportSize({ width: 360, height: 740 });
  await page.getByRole('button', { name: 'বাং', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'শনাক্তকরণ নীতি' })).toBeVisible();
  await expect.poll(() => overflow(page)).toBeLessThanOrEqual(0);
  await page.screenshot({ path: 'test-results/policies-360-bn.png', fullPage: true });
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.getByRole('button', { name: 'EN', exact: true }).click();

  await page.goto('/stock-in/new');
  await pick(page, 'Warehouse', 'Central Store');
  await page.getByLabel('Item', { exact: true }).fill(sku);
  await option(page, sku).click();
  await page.getByLabel('Location', { exact: true }).fill('A-01-R1-S1');
  await page.locator('.ant-select-tree-title', { hasText: 'A-01-R1-S1' }).click();
  await page.getByRole('textbox', { name: 'Quantity' }).fill('1');
  await page.getByLabel('Unit cost').fill('5');
  await page.getByRole('button', { name: 'Post', exact: true }).click();
  await expect(page.getByText('Scan the items that have to be scanned').first()).toBeVisible();

  // the refused draft has its own page: scan there, once it has loaded
  await expect(page.getByRole('heading', { name: 'Stock in: Draft' })).toBeVisible();
  const box = page.getByRole('textbox', { name: 'Scan or type a code' });
  await box.focus();
  await page.keyboard.type(sku, { delay: 2 });
  await page.keyboard.press('Enter');
  await expect(page.getByRole('textbox', { name: 'Quantity' })).toHaveValue('2');
  await page.getByRole('button', { name: 'Post', exact: true }).click();
  await expect(page.getByRole('heading', { name: /^RCV-/ })).toBeVisible();
});

test('an administrator takes the rule off again', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  await page.goto('/admin/identification');
  const row = page.getByRole('row', { name: new RegExp(stock.bulk.sku) });
  await row.getByRole('button', { name: 'Remove' }).click();
  await expect(row).toHaveCount(0);
});
