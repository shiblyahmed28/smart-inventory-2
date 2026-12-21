import { expect, test } from '@playwright/test';
import type { Locator, Page } from '@playwright/test';
import { randomInt } from 'node:crypto';
import { demoCredentials } from './demo-users';

// Sub-phase 3.4: master data screens, against the seeded demo.
async function signInAs(page: Page, username: string) {
  const { user, password } = demoCredentials(username);
  await page.goto('/');
  await page.waitForURL(/\/auth\/realms\/smart-inventory\//);
  await page.locator('#username').fill(user);
  await page.locator('#password').fill(password);
  await page.locator('#kc-login').click();
  await expect(page.getByRole('complementary')).toBeVisible();
}
const link = (page: Page, name: string) =>
  page.getByRole('complementary').getByRole('link', { name, exact: true });

/** Open an antd Select / TreeSelect and take its first entry; returns once the list has closed again. */
async function chooseFirst(page: Page, field: Locator) {
  const open = page.locator('.ant-select-dropdown:visible');
  // a click on a list that is still moving into place can miss and leave it open: try again then
  await expect(async () => {
    await field.click();
    await open
      .locator('.ant-select-item-option, .ant-select-tree-node-content-wrapper')
      .first()
      .click({ timeout: 3_000 });
    await expect(open).toHaveCount(0, { timeout: 2_000 });
  }).toPass({ timeout: 20_000 });
}

const BN_DIGITS = '০১২৩৪৫৬৭৮৯';
const bn = (n: number) => String(n).replace(/\d/g, (d) => BN_DIGITS.charAt(Number(d)));

test('an item with a custom field is created, then found by its Bangla name', async ({ page }) => {
  const stamp = randomInt(100000, 999999);
  const code = `e2e_${stamp}`;
  const label = `E2E note ${stamp}`;
  const nameEn = `E2E test item ${stamp}`;
  const nameBn = `পরীক্ষার পণ্য ${bn(stamp)}`;
  await signInAs(page, 'orgadmin');

  // 1. define the custom field
  await link(page, 'Custom fields').click();
  await page.getByRole('button', { name: 'New field' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Code').fill(code);
  await dialog.getByLabel('Label (English)').fill(label);
  await dialog.getByRole('button', { name: 'Save' }).click();
  await expect(dialog).toBeHidden();
  // earlier runs leave their fields behind: look for this one rather than expect it on the first page
  await page.getByPlaceholder('Search code or label…').fill(code);
  await page.getByPlaceholder('Search code or label…').press('Enter');
  await expect(page.getByRole('cell', { name: code })).toBeVisible();

  // 2. create an item that uses it
  await link(page, 'Items').click();
  await page.getByRole('button', { name: 'New item' }).click();
  await page.getByLabel('Name (English)').fill(nameEn);
  await page.getByLabel('Name (Bangla)').fill(nameBn);
  await chooseFirst(page, page.getByLabel('Item type'));
  await chooseFirst(page, page.getByLabel('Category'));
  await chooseFirst(page, page.getByLabel('Base unit'));
  await page.getByLabel(label).fill('kept on the shelf');
  await page.getByRole('button', { name: 'Save' }).click();

  // 3. the new item's page shows the value on its Custom fields tab
  await expect(page.getByRole('tab', { name: 'General' })).toBeVisible();
  await page.getByRole('tab', { name: 'Custom fields' }).click();
  await expect(page.getByText('kept on the shelf')).toBeVisible();

  // 4. it is found by searching its Bangla name
  await link(page, 'Items').click();
  const search = page.getByRole('searchbox', { name: /Search SKU/ });
  await search.fill(nameBn);
  await search.press('Enter');
  await expect(page.getByRole('row', { name: new RegExp(nameEn) })).toBeVisible();
  await expect(page.getByRole('row')).toHaveCount(2); // header + the one match

  // clean up what can be cleaned: the item is deactivated (it is never deleted), the field too
  await page
    .getByRole('link', { name: /^[A-Z0-9]+-\d+$/ })
    .first()
    .click();
  await page.getByRole('button', { name: 'Deactivate' }).click();
  await expect(page.getByRole('button', { name: 'Reactivate' })).toBeVisible();
  await link(page, 'Custom fields').click();
  await page.getByPlaceholder('Search code or label…').fill(code);
  await page.getByPlaceholder('Search code or label…').press('Enter');
  await page
    .getByRole('row', { name: new RegExp(code) })
    .getByRole('button', { name: 'Deactivate' })
    .click();
  await expect(
    page.getByRole('row', { name: new RegExp(code) }).getByText('Inactive'),
  ).toBeVisible();
});

test('an item without movements has editable tracking mode and base unit', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  await link(page, 'Items').click();
  await expect(page.getByRole('row').nth(1)).toBeVisible();
  // a freshly seeded item has no movements: its fields are editable
  await page
    .getByRole('link', { name: /^[A-Z0-9]+-\d+$/ })
    .first()
    .click();
  await page.getByRole('button', { name: 'Edit' }).click();
  await expect(page.getByLabel('Tracking mode')).toBeEnabled();
  await expect(page.getByLabel('Base unit')).toBeEnabled();
  await expect(
    page.getByText(/cannot be changed because this item has stock movements/),
  ).toHaveCount(0);
});

test('the setup checklist and the master data screens open and work at phone width', async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await signInAs(page, 'orgadmin');
  await page.goto('/admin/setup');
  await expect(page.getByRole('heading', { name: 'Setup checklist' })).toBeVisible();
  await expect(page.getByTestId('setup-uoms').getByText('Done')).toBeVisible();
  // since 4.3 the warehouse steps count real rows (the demo has warehouses and locations); opening stock is a real step since 6.1
  await expect(page.getByTestId('setup-warehouses').getByText('Done')).toBeVisible();
  await expect(page.getByTestId('setup-locations').getByText('Done')).toBeVisible();
  await expect(
    page.getByTestId('setup-openingStock').getByRole('link', { name: 'Open' }),
  ).toHaveAttribute('href', '/opening-stock');
  for (const [path, heading] of [
    ['/units', 'Units of measure'],
    ['/categories', 'Categories'],
    ['/item-types', 'Item types'],
    ['/brands', 'Brands'],
    ['/manufacturers', 'Manufacturers'],
    ['/suppliers', 'Suppliers'],
    ['/parties', 'Receivers and customers'],
    ['/admin/custom-fields', 'Custom fields'],
    ['/items', 'Items'],
    ['/warehouses', 'Warehouses'],
    ['/warehouses/levels', 'Location level names'],
  ] as const) {
    await page.goto(path);
    await expect(page.getByRole('heading', { name: heading, exact: true })).toBeVisible();
    // nothing makes the page scroll sideways
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(1);
  }
});
