import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';
import { demoCredentials } from './demo-users';
import { postStock } from './stock-helpers';
import type { PostedStock } from './stock-helpers';

// Sub-phase 6.7: stock below the reorder point raises one warning, mails the Store In-Charge and can be acknowledged.

const MAILPIT = process.env.MAILPIT_URL ?? 'http://localhost:18025';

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
  stock = postStock({ reorderPoint: 2000 });
});

test('a low item is listed, mailed and acknowledged', async ({ page, request }) => {
  test.setTimeout(180_000);
  await signInAs(page, 'nazrul');
  await page.getByRole('complementary').getByRole('link', { name: 'Low stock' }).click();
  const row = page.getByRole('row').filter({ hasText: stock.bulk.sku });
  await expect(row).toContainText('Open');

  await expect
    .poll(
      async () => {
        const found = await request.get(`${MAILPIT}/api/v1/search`, {
          params: { query: `subject:"Low stock: ${stock.bulk.sku}"` },
        });
        return ((await found.json()) as { messages_count: number }).messages_count;
      },
      { timeout: 60_000 },
    )
    .toBeGreaterThan(0);

  await row.getByRole('button', { name: 'Acknowledge' }).click();
  await expect(row).toContainText('Acknowledged');
  await expect(row.getByRole('button', { name: 'Acknowledge' })).toHaveCount(0);

  await page.getByRole('button', { name: 'বাং', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'কম মজুত' })).toBeVisible();
  await page.screenshot({ path: 'test-results/reorder-bn.png', fullPage: true });
  await page.getByRole('button', { name: 'EN', exact: true }).click();
  for (const theme of ['classic', 'light', 'dark', 'green']) {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.locator(`[data-theme-id="${theme}"]`).click();
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
    await page.setViewportSize({ width: 360, height: 740 });
    await expect(page.getByRole('heading', { name: 'Low stock' })).toBeVisible();
    await expect.poll(() => overflow(page), { message: theme }).toBeLessThanOrEqual(0);
    await page.waitForTimeout(600); // the theme change is animated
    await page.screenshot({ path: `test-results/reorder-360-${theme}.png`, fullPage: true });
  }
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.locator('[data-theme-id="classic"]').click();
});
