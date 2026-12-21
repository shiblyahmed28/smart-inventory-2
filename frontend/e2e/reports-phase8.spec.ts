import { expect, test } from '@playwright/test';
import type { Download, Page } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { demoCredentials } from './demo-users';

// Sub-phase 8.4: the report list and runner, on the running stack.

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
  page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

async function download(page: Page, button: string): Promise<{ name: string; bytes: Buffer }> {
  const wait = page.waitForEvent('download');
  await page.getByRole('button', { name: button, exact: true }).click();
  const got: Download = await wait;
  return { name: got.suggestedFilename(), bytes: readFileSync(await got.path()) };
}

async function openRunner(page: Page) {
  await page.getByRole('link', { name: 'Reports', exact: true }).click();
  await page.getByRole('link', { name: 'Stock balance' }).click();
  await expect(page.getByRole('heading', { name: 'Stock balance' })).toBeVisible();
}

test.describe.configure({ mode: 'serial' });

test('run, change the columns and export: the files hold only what was chosen', async ({
  page,
}) => {
  await signInAs(page, 'sumi');
  await openRunner(page);
  const header = page.locator('thead');
  await expect(header.getByText('Item code')).toBeVisible();
  await expect(page.getByText(/counted: WH-A, WH-B/)).toBeVisible();

  for (const name of ['Warehouse', 'Item', 'Unit', 'Reserved', 'Available'])
    await page.getByRole('checkbox', { name, exact: true }).uncheck();
  // few rows: a PDF over the page limit is made in the background, and stock grows with every run
  await page.getByPlaceholder('Item code or name').fill('CAB-0000');
  await page.getByRole('button', { name: 'Run', exact: true }).click();
  await expect(header.getByText('Reserved')).toHaveCount(0);

  const csv = await download(page, 'CSV');
  expect(csv.name).toMatch(/^stock_balance-.*\.csv$/);
  const lines = csv.bytes
    .toString('utf-8')
    .replace(/^\uFEFF/, '')
    .split(/\r?\n/);
  expect(lines[0]).toBe('Item code,On hand');
  const xlsx = await download(page, 'XLSX');
  expect(xlsx.name).toMatch(/\.xlsx$/);
  expect(xlsx.bytes.subarray(0, 2).toString()).toBe('PK');
  const pdf = await download(page, 'PDF');
  expect(pdf.bytes.subarray(0, 4).toString()).toBe('%PDF');
});

test('a saved report comes back with its choice, and the history is kept', async ({ page }) => {
  await signInAs(page, 'sumi');
  await openRunner(page);
  const name = `E2E ${Date.now()}`;
  await page.getByText('Combined', { exact: true }).click();
  await page.getByRole('button', { name: 'Save as…' }).click();
  await page.getByRole('dialog').getByLabel('Name').fill(name);
  await page.getByRole('dialog').getByRole('button', { name: 'Save', exact: true }).click();
  await expect(page.getByText('Report saved.')).toBeVisible();

  await page.getByRole('link', { name: 'Reports', exact: true }).click();
  await page.getByRole('tab', { name: 'Saved' }).click();
  await page.getByRole('link', { name }).click();
  await expect(page.locator('thead').getByText('Item code')).toBeVisible();
  await expect(page.locator('.ant-segmented-item-selected')).toHaveText('Combined');

  await page.getByRole('link', { name: 'Reports', exact: true }).click();
  await page.getByRole('tab', { name: 'History' }).click();
  await expect(page.getByRole('row', { name: /Stock balance/ }).first()).toBeVisible();
  await page.getByRole('tab', { name: 'Saved' }).click();
  await page.getByRole('button', { name: `Remove ${name}` }).click();
  await expect(page.getByRole('link', { name })).toHaveCount(0);
});

test('the stock enquiry exports with its filters', async ({ page }) => {
  await signInAs(page, 'sumi');
  await page.getByRole('link', { name: 'Stock enquiry' }).click();
  await page.getByRole('button', { name: 'Export', exact: true }).click();
  const wait = page.waitForEvent('download');
  await page.getByRole('menuitem', { name: 'CSV' }).click();
  expect((await wait).suggestedFilename()).toMatch(/^stock_balance-.*\.csv$/);
});

test('the four themes, Bangla and a phone', async ({ page }) => {
  await signInAs(page, 'sumi');
  await openRunner(page);
  for (const theme of ['Light', 'Dark', 'Green', 'Classic']) {
    await page.getByRole('button', { name: theme, exact: true }).click();
    await expect(page.getByRole('button', { name: 'PDF', exact: true })).toBeVisible();
    await page.screenshot({ path: `test-results/reports-${theme}.png` });
  }
  await page.getByRole('button', { name: 'বাং', exact: true }).click();
  try {
    await expect(page.getByRole('heading', { name: 'মজুত স্থিতি' })).toBeVisible();
    await page.setViewportSize({ width: 360, height: 740 });
    await expect(page.getByRole('complementary')).not.toBeInViewport();
    expect(await overflow(page)).toBeLessThanOrEqual(0);
    await page.screenshot({ path: 'test-results/reports-360-bn.png', fullPage: false });
  } finally {
    // the language is kept for the person: the next spec expects English
    await page.setViewportSize({ width: 1280, height: 720 });
    await page.getByRole('button', { name: 'EN', exact: true }).click();
  }
});

test('someone without reports has no menu entry and no page', async ({ page }) => {
  await signInAs(page, 'guard');
  await expect(page.getByRole('link', { name: 'Reports', exact: true })).toHaveCount(0);
  await page.goto('/reports');
  await expect(page.getByRole('heading', { name: 'Stock balance' })).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Stock balance' })).toHaveCount(0);
});

test('every report of the standard pack opens and answers', async ({ page }) => {
  test.setTimeout(240_000);
  await signInAs(page, 'orgadmin');
  const names = [
    'Stock balance',
    'Stock valuation',
    'Item ledger (bin card)',
    'Movement register',
    'Receipts register',
    'Issues register',
    'Transfers and in transit',
    'Low stock and reorder',
    'Near expiry',
    'Damaged, quarantined and lost',
    'Slow-moving and non-moving stock',
    'Stock ageing',
    'Opening stock statement',
    'Outstanding requisitions',
    'Items in custody',
    'Overdue custody',
    'Issued against requested',
    'Entitlement usage',
    'User activity',
    'Audit trail',
  ];
  const failed: string[] = [];
  page.on('response', (r) => {
    if (r.url().includes('/api/v1/reports/') && r.status() >= 400)
      failed.push(`${r.status()} ${r.url()}`);
  });
  for (const [index, name] of names.entries()) {
    await page.getByRole('link', { name: 'Reports', exact: true }).click();
    await page.getByRole('link', { name, exact: true }).click();
    await expect(page.getByRole('heading', { name })).toBeVisible();
    if (name === 'Item ledger (bin card)') {
      await expect(page.getByText('Choose: Item')).toBeVisible();
      await page.locator('.report-filters').getByRole('combobox').last().fill('CAB-00018');
      await page.locator('.ant-select-item-option', { hasText: 'CAB-00018' }).click();
      await page.getByRole('button', { name: 'Run', exact: true }).click();
      await expect(page.getByRole('cell', { name: 'Opening balance' }).first()).toBeVisible();
    }
    await expect(page.getByRole('table', { name })).toBeVisible();
    await expect(page.locator('.ant-spin-spinning')).toHaveCount(0);
    await expect(page.getByText('The reports could not be loaded.')).toHaveCount(0);
    await page.screenshot({ path: `test-results/pack-${index + 1}.png` });
    if (name === 'Opening stock statement') {
      const pdf = await download(page, 'PDF');
      expect(pdf.bytes.subarray(0, 4).toString()).toBe('%PDF');
    }
  }
  expect(failed).toEqual([]);
});

test('the issues register and the item ledger in Bangla on a phone', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  await page.getByRole('button', { name: 'বাং', exact: true }).click();
  try {
    await page.goto('/reports/run/issues_register');
    await expect(page.getByRole('heading', { name: 'প্রদান রেজিস্টার' })).toBeVisible();
    await page.setViewportSize({ width: 360, height: 740 });
    await expect(page.locator('.ant-spin-spinning')).toHaveCount(0);
    expect(await overflow(page)).toBeLessThanOrEqual(0);
    await page.screenshot({ path: 'test-results/pack-issues-360-bn.png', fullPage: true });
    await page.goto('/reports/run/item_ledger');
    await expect(page.getByRole('heading', { name: /পণ্যের খতিয়ান/ })).toBeVisible();
    expect(await overflow(page)).toBeLessThanOrEqual(0);
    await page.screenshot({ path: 'test-results/pack-ledger-360-bn.png', fullPage: true });
  } finally {
    await page.setViewportSize({ width: 1280, height: 720 });
    await page.getByRole('button', { name: 'EN', exact: true }).click();
  }
});

test('the list pages export the report behind them', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  for (const [path, report] of [
    ['/stock/ledger', 'movement_register'],
    ['/stock-in', 'receipts_register'],
    ['/stock-out', 'issues_register'],
    ['/transfers', 'transfers'],
    ['/reorder-events', 'low_stock'],
  ]) {
    await page.goto(path!);
    await page.getByRole('button', { name: 'Export', exact: true }).click();
    const wait = page.waitForEvent('download');
    await page.getByRole('menuitem', { name: 'CSV' }).click();
    expect((await wait).suggestedFilename()).toMatch(new RegExp(`^${report}-.*\\.csv$`));
  }
});
