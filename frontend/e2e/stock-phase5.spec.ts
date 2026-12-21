import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';
import { demoCredentials } from './demo-users';
import { postStock } from './stock-helpers';
import type { PostedStock } from './stock-helpers';

// Sub-phase 5.6: stock enquiry, ledger viewer, transaction reversal, unit and lot pages, item tabs.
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

async function search(page: Page, sku: string) {
  const box = page.getByRole('searchbox', { name: 'Search item, SKU or name' });
  await box.fill(sku);
  await box.press('Enter');
}

let stock: PostedStock;
test.beforeAll(() => {
  stock = postStock();
});

test('stock enquiry: totals, drill-down to the unit, lots and the item tabs', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  await page.getByRole('complementary').getByRole('link', { name: 'Stock enquiry' }).click();

  await search(page, stock.bulk.sku);
  const table = page.getByRole('table', { name: 'Stock enquiry' });
  await expect(table.getByRole('row', { name: new RegExp(stock.bulk.sku) })).toContainText('1,500');
  await expect(table).toContainText('৳18,51,750.00'); // 1500 x 1234.5, grouped the Bangladeshi way
  await expect(page.locator('.data-table tfoot')).toContainText('৳18,51,750.00');
  await expect(page.getByRole('button', { name: 'Export', exact: true })).toBeEnabled();

  await search(page, stock.serialized.sku);
  await table.getByRole('button', { name: 'Units' }).click();
  await page.getByRole('link', { name: stock.serialized.oid }).click();
  await expect(page.getByRole('heading', { name: stock.serialized.oid })).toBeVisible();
  await expect(page.getByRole('table', { name: 'History' })).toContainText('Receipt');
  await page.getByRole('tab', { name: 'Contents' }).click();
  await expect(page.getByText('Nothing is packed inside')).toBeVisible();

  await page.goto('/stock/lots');
  // every earlier run left a lot expiring the same day, so ask for this one
  await page.getByPlaceholder('Search lot or item').fill(stock.lot.lotNo);
  await page.getByPlaceholder('Search lot or item').press('Enter');
  await page.getByLabel('Expiry from').fill('2030-01-01');
  await page.getByLabel('Expiry to').fill('2030-12-31');
  await expect(page.getByRole('table', { name: 'Lots' })).toContainText(stock.lot.lotNo);
  await page.getByLabel('Expiry to').fill('2030-01-01');
  await expect(page.getByRole('table', { name: 'Lots' })).not.toContainText(stock.lot.lotNo);

  await page.goto(`/items/${stock.bulk.id}?tab=stock`);
  await expect(page.getByRole('table', { name: 'Stock enquiry' })).toContainText('1,500');
  await page.getByRole('tab', { name: 'Ledger' }).click();
  await expect(page.getByRole('table', { name: 'Stock ledger' })).toContainText('+1,500');
});

test('Bangla digits, the four themes and a 360 px screen', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  await page.goto('/stock');
  await search(page, stock.bulk.sku);
  await page.getByRole('button', { name: 'বাং', exact: true }).click();
  const table = page.getByRole('table', { name: 'মজুদ অনুসন্ধান' });
  await expect(table).toContainText('৳১৮,৫১,৭৫০.০০');
  await expect(table).toContainText('১,৫০০');
  await page.getByRole('button', { name: 'EN', exact: true }).click();

  for (const theme of ['classic', 'light', 'dark', 'green']) {
    await page.setViewportSize({ width: 1280, height: 800 }); // the switcher is in the sidebar
    await page.locator(`[data-theme-id="${theme}"]`).click();
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
    await page.setViewportSize({ width: 360, height: 740 });
    for (const path of [
      '/stock',
      '/stock/ledger',
      '/stock/lots',
      `/items/${stock.bulk.id}?tab=stock`,
    ]) {
      await page.goto(path);
      await expect(page.locator('h1')).toBeVisible();
      await expect
        .poll(() => overflow(page), { message: `${path} in ${theme}` })
        .toBeLessThanOrEqual(0);
    }
    await page.goto('/stock');
  }
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.locator('[data-theme-id="classic"]').click();
});

test('a transaction is reversed only with a reason and its typed number', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  await page.goto(`/stock/ledger?item=${stock.bulk.id}`);
  await page.getByRole('link', { name: stock.receipt }).click();
  await expect(page.getByRole('heading', { name: stock.receipt })).toBeVisible();
  await page.getByRole('tab', { name: 'Audit' }).click();
  await expect(page.getByText('inventory.transaction.posted')).toBeVisible();

  await page.getByRole('button', { name: 'Reverse' }).click();
  const dialog = page.getByRole('dialog');
  const ok = dialog.getByRole('button', { name: 'Reverse' });
  await expect(ok).toBeDisabled();
  await dialog.getByRole('textbox', { name: 'Reason for the reversal' }).fill('E2E: entered twice');
  await expect(ok).toBeDisabled();
  await dialog.getByRole('textbox', { name: new RegExp(stock.receipt) }).fill(stock.receipt);
  await ok.click();
  await expect(dialog).toBeHidden();
  await expect(page.getByText('Reversed by')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Reverse' })).toHaveCount(0);
});

test('a keeper sees only their warehouse and no reversal; no stock role, no stock menu', async ({
  browser,
}) => {
  const keeper = await (await browser.newContext()).newPage();
  await signInAs(keeper, 'hossain'); // WH-B only: the WH-A stock above does not exist for this person
  await keeper.goto('/stock');
  await search(keeper, stock.lot.lotNo.slice(2));
  await expect(keeper.getByText('No stock found')).toBeVisible();

  const other = await (await browser.newContext()).newPage();
  await signInAs(other, 'rahima');
  await expect(
    other.getByRole('complementary').getByRole('link', { name: 'Stock enquiry' }),
  ).toHaveCount(0);
  await other.goto('/stock');
  await expect(other.getByRole('table', { name: 'Stock enquiry' })).toHaveCount(0);
});
