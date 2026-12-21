import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';
import { demoCredentials } from './demo-users';
import { postStock } from './stock-helpers';
import type { PostedStock } from './stock-helpers';

// Sub-phase 7.2: what a keyboard-wedge scanner types becomes lines; the server keeps how each was entered.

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

// Chromium's made-up camera stands in for a real one: it shows that the camera opens, not that a label is read
test.use({
  actionTimeout: 10_000,
  permissions: ['camera'],
  launchOptions: {
    args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'],
  },
});

const overflow = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);

async function pick(page: Page, label: string, text: string) {
  await page.getByLabel(label, { exact: true }).click();
  await page
    .locator('.ant-select-dropdown:visible .ant-select-item-option', { hasText: text })
    .first()
    .click();
}

let stock: PostedStock;
test.beforeAll(() => {
  stock = postStock({});
});

/** A wedge scanner: the whole code in a few milliseconds, then Enter. */
async function scanIn(page: Page, value: string) {
  const box = page.getByRole('textbox', { name: 'Scan or type a code' });
  await box.focus();
  await page.keyboard.type(value, { delay: 2 });
  await page.keyboard.press('Enter');
}

test('scans add and increment lines on a stock-in', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  await page.goto('/stock-in/new');
  await scanIn(page, stock.bulk.sku);
  await expect(page.getByText('Choose the warehouse first.')).toBeVisible();
  await pick(page, 'Warehouse', 'Central Store');
  await scanIn(page, stock.bulk.sku);
  await expect(page.getByText(`Added ${stock.bulk.sku}`)).toBeVisible();
  await scanIn(page, stock.bulk.sku);
  await expect(page.getByText(`${stock.bulk.sku}`).and(page.getByText(/now 2/))).toBeVisible();
  await expect(page.getByRole('textbox', { name: 'Quantity' })).toHaveValue('2');
  await scanIn(page, stock.lot.sku);
  await expect(page.getByRole('textbox', { name: 'Quantity' })).toHaveCount(2);
  await scanIn(page, 'no-such-code');
  await expect(page.getByText('Nothing here has the code no-such-code.')).toBeVisible();

  await page.setViewportSize({ width: 360, height: 740 });
  await expect.poll(() => overflow(page)).toBeLessThanOrEqual(0);
  await page.screenshot({ path: 'test-results/scan-360.png', fullPage: true });
  await page.setViewportSize({ width: 1280, height: 800 });

  // the lot item needs a lot number before it can be saved: take its line off
  await page
    .getByRole('button', { name: /Remove/ })
    .last()
    .click();
  const saved = page.waitForResponse(
    (r) => r.url().includes('/api/v1/stock-in/') && r.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Save draft' }).click();
  const body = (await (await saved).json()) as {
    lines: { identification_method: string; scanned_values: string[] }[];
  };
  expect(body.lines[0]).toMatchObject({
    identification_method: 'SCAN',
    scanned_values: [stock.bulk.sku, stock.bulk.sku],
  });
});

test('the camera opens and closes, with the ZXing fallback where the browser has no detector', async ({
  page,
}) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await signInAs(page, 'orgadmin');
  await page.goto('/stock-in/new');
  await page.getByRole('button', { name: 'Camera' }).click();
  const dialog = page.getByRole('dialog', { name: 'Scan with the camera' });
  await expect
    .poll(() => dialog.locator('video').evaluate((v) => (v as HTMLVideoElement).videoWidth))
    .toBeGreaterThan(0);
  await dialog.getByRole('button', { name: 'Done' }).click();
  await expect(dialog).toBeHidden();
  expect(errors).toEqual([]);
});
