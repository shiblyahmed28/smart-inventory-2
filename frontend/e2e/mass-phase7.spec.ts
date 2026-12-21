import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';
import { demoCredentials } from './demo-users';
import { postStock } from './stock-helpers';
import type { PostedStock } from './stock-helpers';

// Sub-phase 7.4: at 360 px, receive three serialized units by scanning, then issue them, with one bad scan and one
// unit scanned again after it has left.

async function signInAs(page: Page, username: string) {
  const { user, password } = demoCredentials(username);
  await page.goto('/');
  await page.waitForURL(/\/auth\/realms\/smart-inventory\//);
  await page.locator('#username').fill(user);
  await page.locator('#password').fill(password);
  await page.locator('#kc-login').click();
  await expect(page.getByRole('complementary')).toBeAttached();
  await page.getByRole('button', { name: 'EN', exact: true }).click();
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
}

test.use({ actionTimeout: 10_000, viewport: { width: 360, height: 740 } });
test.describe.configure({ mode: 'serial' });

const overflow = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);

const option = (page: Page, text: string | RegExp) =>
  page.locator('.ant-select-dropdown:visible .ant-select-item-option', { hasText: text }).first();

async function pick(page: Page, label: string, text: string) {
  await page.getByLabel(label, { exact: true }).click();
  await option(page, text).click();
}

/** A wedge scanner: the whole code in a few milliseconds, then Enter. */
async function scan(page: Page, value: string) {
  const box = page.getByRole('textbox', { name: /^Scan/ });
  await box.focus();
  await page.keyboard.type(value, { delay: 2 });
  await page.keyboard.press('Enter');
}

let stock: PostedStock;
let serials: string[];
test.beforeAll(() => {
  stock = postStock({});
  serials = [1, 2, 3].map((n) => `M-${stock.stamp}-${n}`);
});

const posted = (page: Page, prefix: string) =>
  expect(page.getByRole('heading', { name: new RegExp(`^Posted as ${prefix}-`) })).toBeVisible();

async function confirm(page: Page, count: number) {
  await page.getByRole('button', { name: `Post (${count})` }).click();
  await page
    .getByRole('dialog')
    .getByRole('button', { name: `Post (${count})` })
    .click();
}

test('mass stock in: serials become units on one receipt', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  await page.goto('/scan/in');
  await pick(page, 'Warehouse', 'Central Store');
  await page.getByRole('button', { name: 'Start scanning' }).click();
  await expect(page.getByText('Nothing scanned yet.')).toBeVisible();
  // the first scan names the item, the rest are serial numbers
  await scan(page, stock.serialized.sku);
  await expect(page.getByTestId('counter-valid')).toContainText('1');
  await page.getByRole('button', { name: 'Remove' }).click();
  await page.getByRole('button', { name: 'Add by hand' }).click();
  await page.getByLabel('Item', { exact: true }).fill(stock.serialized.sku);
  await option(page, stock.serialized.sku).click();
  await page.getByLabel('Location', { exact: true }).click();
  await page.locator('.ant-select-tree-title', { hasText: 'A-01-R1-S1' }).click();
  await page.getByLabel('Unit cost').fill('12');
  await page.getByLabel('Serial number').fill(serials[0] as string);
  await page.getByRole('button', { name: 'Add rows' }).click();
  await expect(page.getByTestId('counter-scanned')).toContainText('1');
  await scan(page, serials[1] as string);
  await scan(page, serials[2] as string);
  await expect(page.getByTestId('counter-valid')).toContainText('3');
  await expect.poll(() => overflow(page)).toBeLessThanOrEqual(0);
  await page.screenshot({ path: 'test-results/mass-in-360.png', fullPage: true });
  await confirm(page, 3);
  await posted(page, 'RCV');
});

test('mass stock out: counters, a bad scan left out, then already issued', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  await page.goto('/scan/out');
  await pick(page, 'Warehouse', 'Central Store');
  await page.getByLabel('Receiver', { exact: true }).fill('rahim');
  await option(page, /Rahim/i).click();
  await page.getByRole('button', { name: 'Start scanning' }).click();
  for (const serial of serials.slice(0, 2)) await scan(page, serial);
  await scan(page, '8901234567890');
  await scan(page, serials[0] as string);
  await expect(page.getByTestId('counter-scanned')).toContainText('3');
  await expect(page.getByTestId('counter-valid')).toContainText('2');
  await expect(page.getByTestId('counter-missing')).toContainText('1');
  await expect.poll(() => overflow(page)).toBeLessThanOrEqual(0);

  // the session is kept on the server
  await page.reload();
  await expect(page.getByTestId('counter-valid')).toContainText('2');
  await page.screenshot({ path: 'test-results/mass-out-360.png', fullPage: true });
  await page.getByRole('button', { name: 'বাং', exact: true }).click();
  await expect(page.getByText('আগেই প্রদত্ত')).toBeVisible();
  await expect.poll(() => overflow(page)).toBeLessThanOrEqual(0);
  await page.screenshot({ path: 'test-results/mass-out-360-bn.png', fullPage: true });
  await page.getByRole('button', { name: 'EN', exact: true }).click();

  await confirm(page, 2);
  await posted(page, 'ISS');

  await page.getByRole('button', { name: 'Scan another' }).click();
  await pick(page, 'Warehouse', 'Central Store');
  await page.getByRole('button', { name: 'Start scanning' }).click();
  await scan(page, serials[0] as string);
  await expect(page.getByTestId('counter-issued')).toContainText('1');
  await expect(page.getByRole('button', { name: 'Post (0)' })).toBeDisabled();
  await page.getByRole('button', { name: 'Discard' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Discard' }).click();
});

test('the app can be installed and its shell is stored', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  const manifest = await page.request.get('/manifest.webmanifest');
  expect(((await manifest.json()) as { start_url: string }).start_url).toBe('/scan/out');
  expect((await page.request.get('/sw.js')).ok()).toBe(true);
  expect((await page.request.get('/icons/icon-192.png')).ok()).toBe(true);
});
