import { expect, test } from '@playwright/test';
import type { Browser, Page } from '@playwright/test';
import { demoCredentials } from './demo-users';
import { ledgerVerify, postCaseStock } from './phase5-helpers';
import type { CaseStock } from './phase5-helpers';
import { openWarehouse } from './warehouse-helpers';

// The live cases of docs/MANUALS.md "Ledger and stock enquiry" (TC-LED-NN).
async function signInAs(page: Page, username: string) {
  const { user, password } = demoCredentials(username);
  await page.goto('/');
  await page.waitForURL(/\/auth\/realms\/smart-inventory\//);
  await page.locator('#username').fill(user);
  await page.locator('#password').fill(password);
  await page.locator('#kc-login').click();
  await expect(page.getByRole('complementary')).toBeVisible();
  // the language is a saved preference of the person: these cases read the English screens
  await page.getByRole('button', { name: 'EN', exact: true }).click();
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
}
async function as(browser: Browser, username: string) {
  const page = await (await browser.newContext()).newPage();
  await signInAs(page, username);
  return page;
}
async function findItem(page: Page, sku: string) {
  await page.goto('/stock');
  const box = page.getByRole('searchbox', { name: 'Search item, SKU or name' });
  await box.fill(sku);
  await box.press('Enter');
  return page.getByRole('table', { name: 'Stock enquiry' });
}
const total = (page: Page) => page.locator('.data-table tfoot');
const option = (page: Page, name: string) =>
  page.locator('.ant-select-dropdown:visible .ant-select-item-option').filter({ hasText: name });

async function reverse(page: Page, number: string, ledgerOf: string) {
  await page.goto(`/stock/ledger?item=${ledgerOf}`);
  await page.getByRole('link', { name: number }).first().click();
  await page.getByRole('button', { name: 'Reverse' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('textbox', { name: 'Reason for the reversal' }).fill('Case: wrong entry');
  await dialog.getByRole('textbox', { name: new RegExp(number) }).fill(number);
  await dialog.getByRole('button', { name: 'Reverse' }).click();
  return dialog;
}

test.describe.configure({ mode: 'serial' });
let stock: CaseStock;
test.beforeAll(() => {
  stock = postCaseStock();
});

test('TC-LED-01/02/03: balances and totals follow the warehouses and the value permission', async ({
  browser,
}) => {
  test.setTimeout(150_000); // five people sign in
  // WH-A: 100 + 50 - 140 + 17 = 27 (17 available, 10 damaged); WH-B: 200
  const seen = [
    ['orgadmin', '227', true],
    ['mgmt', '227', true],
    ['sumi', '227', false],
    ['abul', '27', false],
    ['hossain', '200', false],
  ] as const;
  for (const [user, quantity, values] of seen) {
    const page = await as(browser, user);
    const table = await findItem(page, stock.bulk.sku);
    await expect(total(page).getByRole('cell', { name: quantity }).first(), user).toBeVisible();
    await expect(table.getByText('WH-A').first()).toHaveCount(user === 'hossain' ? 0 : 1);
    await expect(table.getByText('WH-B')).toHaveCount(user === 'abul' ? 0 : 1);
    if (values) await expect(total(page), user).toContainText('৳2,270.00');
    else await expect(total(page), user).not.toContainText(/৳\d/);
    await page.context().close();
  }
});

test('TC-LED-04: status filter, empty rows and a saved filter', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  const table = await findItem(page, stock.bulk.sku);
  await page.getByRole('combobox', { name: 'Status' }).click();
  await option(page, 'Damaged').click();
  await expect(table.getByRole('row', { name: new RegExp(stock.bulk.sku) })).toHaveCount(1);
  await expect(total(page).getByRole('cell', { name: '10' }).first()).toBeVisible();

  const name = `Case damaged ${stock.stamp}`;
  await page.getByRole('button', { name: 'Save filter', exact: true }).click();
  await page.getByRole('textbox', { name: 'Filter name' }).fill(name);
  await page.getByRole('dialog').getByRole('button', { name: 'Save' }).click();
  await expect(page.getByRole('dialog')).toBeHidden();
  await page.reload();
  await page.getByRole('combobox', { name: 'Saved filters' }).click();
  await option(page, name).click();
  await expect(page.getByRole('searchbox', { name: 'Search item, SKU or name' })).toHaveValue(
    stock.bulk.sku,
  );
  await expect(total(page).getByRole('cell', { name: '10' }).first()).toBeVisible();
  await page.getByRole('button', { name: 'Delete saved filter' }).click(); // leave no trace
});

test('TC-LED-05/06: the ledger filters by type and the bin card runs to the balance', async ({
  page,
}) => {
  await signInAs(page, 'orgadmin');
  await page.goto(`/stock/ledger?item=${stock.bulk.id}&txn_type=ISSUE`);
  const ledger = page.getByRole('table', { name: 'Stock ledger' });
  await expect(ledger).toContainText('-140');
  await expect(ledger).not.toContainText('Receipt');

  await page.goto(`/items/${stock.bulk.id}?tab=ledger`);
  await page.locator('.filter-wide .ant-select').click();
  await page.keyboard.type('Central');
  await option(page, 'WH-A').click();
  const card = page.getByRole('table', { name: 'Bin card' });
  await expect(page.getByText(/Closing balance:\s*27/)).toBeVisible();
  const balances = card.locator('tbody tr.ant-table-row td:last-child');
  // in 100, in 50, out 140, in 17, then a status change: it moves nothing out of the warehouse
  await expect(balances).toHaveText(['100', '150', '10', '27', '27']);
});

test('TC-LED-07/08: a reversal puts the stock back; one that would go below zero writes nothing', async ({
  page,
}) => {
  await signInAs(page, 'orgadmin');
  // 27 in WH-A; reversing the receipt of 100 would leave less than nothing
  const refused = await reverse(page, stock.numbers.used, stock.bulk.id);
  await expect(page.getByText(/not enough|insufficient/i).first()).toBeVisible();
  await expect(refused).toBeVisible();
  await refused.getByRole('button', { name: 'Cancel' }).click();
  await findItem(page, stock.bulk.sku);
  await expect(total(page).getByRole('cell', { name: '227' }).first()).toBeVisible();

  const done = await reverse(page, stock.numbers.wrong, stock.bulk.id);
  await expect(done).toBeHidden();
  await expect(page.getByText('Reversed by')).toBeVisible();
  await page.getByRole('link', { name: /^REV-/ }).click();
  await expect(page.getByRole('link', { name: stock.numbers.wrong })).toBeVisible();
  await findItem(page, stock.bulk.sku);
  await expect(total(page).getByRole('cell', { name: '210' }).first()).toBeVisible();
});

test('TC-LED-09: only a holder of the reverse permission is offered it', async ({ browser }) => {
  for (const [user, offered] of [
    ['abul', 0],
    ['nazrul', 1],
  ] as const) {
    const page = await as(browser, user);
    await page.goto(`/stock/ledger?item=${stock.bulk.id}`);
    await page.getByRole('link', { name: stock.numbers.a }).first().click();
    await expect(page.getByRole('heading', { name: stock.numbers.a })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Reverse' }), user).toHaveCount(offered);
    await page.context().close();
  }
});

test('TC-LED-10: three serialized items are three units of one, each with its own barcode', async ({
  page,
}) => {
  await signInAs(page, 'orgadmin');
  expect(stock.serialized.oids).toHaveLength(3);
  const table = await findItem(page, stock.serialized.sku);
  await table.getByRole('button', { name: 'Units' }).click();
  for (const oid of stock.serialized.oids)
    await expect(page.getByRole('link', { name: oid })).toBeVisible();
  await page.getByRole('link', { name: stock.serialized.oids[0] }).click();
  await expect(page.getByText('WH-A /')).not.toHaveCount(0); // the official location
  await page.getByRole('tab', { name: 'Identifiers' }).click();
  await expect(page.getByRole('table', { name: 'Identifiers' })).toContainText('BARCODE');
});

test('TC-LED-11: an item with movements keeps its tracking mode and base unit', async ({
  page,
}) => {
  await signInAs(page, 'orgadmin');
  await page.goto(`/items/${stock.bulk.id}/edit`);
  await expect(page.getByLabel('Base unit')).toBeDisabled();
});

test('TC-LED-12: a warehouse that holds stock cannot be deactivated', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  await openWarehouse(page, 'WH-A'); // searched for: E2E warehouses fill the first page
  await page.getByRole('button', { name: 'Deactivate' }).first().click();
  await expect(page.getByText(/still holds stock/).first()).toBeVisible();
  await expect(page.getByRole('button', { name: 'Reactivate' })).toHaveCount(0);
});

test('TC-LED-13: ledger-verify agrees after all of the above', () => {
  expect(ledgerVerify()).toContain('Ledger verified');
});
