import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';
import { randomInt } from 'node:crypto';
import { demoCredentials } from './demo-users';

// Sub-phase 3.6: the manual cases of docs/MANUALS.md (TC-MD / TC-IMP) that are walked live in the browser.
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

const BN_DIGITS = '০১২৩৪৫৬৭৮৯';
const bn = (n: number) => String(n).replace(/\d/g, (d) => BN_DIGITS.charAt(Number(d)));

test('TC-MD-02: a unit is added, a repeated code is refused, and it can be deactivated', async ({
  page,
}) => {
  const code = `U${randomInt(100000, 999999)}`;
  await signInAs(page, 'orgadmin');
  await link(page, 'Units').click();
  const add = async () => {
    await page.getByRole('button', { name: 'New unit' }).click();
    const dialog = page.getByRole('dialog');
    await dialog.getByLabel('Code').fill(code);
    await dialog.getByLabel('Name (English)').fill(`Case unit ${code}`);
    await dialog.getByRole('button', { name: 'Save' }).click();
    return dialog;
  };
  await add();
  // the list is paged and sorted by code, and every run leaves a unit behind: look for this one by its code
  await page.getByPlaceholder(/Search code or name/).fill(code);
  await page.getByPlaceholder(/Search code or name/).press('Enter');
  await expect(page.getByRole('cell', { name: code, exact: true })).toBeVisible();
  const again = await add(); // the same code again
  await expect(again.getByText(/already used/i)).toBeVisible();
  await again.getByRole('button', { name: 'Cancel' }).click();
  await page
    .getByRole('row', { name: new RegExp(code) })
    .getByRole('button', { name: 'Deactivate' })
    .click();
  await expect(
    page.getByRole('row', { name: new RegExp(code) }).getByText('Inactive'),
  ).toBeVisible();
});

test('TC-MD-08: a supplier with a Bangla name is added and found by it', async ({ page }) => {
  const stamp = randomInt(100000, 999999);
  const nameBn = `পরীক্ষা সরবরাহকারী ${bn(stamp)}`;
  await signInAs(page, 'orgadmin');
  await link(page, 'Suppliers').click();
  await page.getByRole('button', { name: 'New supplier' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Code').fill(`S${stamp}`);
  await dialog.getByLabel('Name (English)').fill(`Case supplier ${stamp}`);
  await dialog.getByLabel('Name (Bangla)').fill(nameBn);
  await dialog.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  const search = page.getByRole('searchbox', { name: /Search code or name/ });
  await search.fill(nameBn);
  await search.press('Enter');
  await expect(page.getByRole('row', { name: new RegExp(`Case supplier ${stamp}`) })).toBeVisible();
  await expect(page.getByRole('row')).toHaveCount(2); // header + the one supplier the Bangla name found
  await page
    .getByRole('row', { name: new RegExp(`Case supplier ${stamp}`) })
    .getByRole('button', { name: 'Deactivate' })
    .click();
  await expect(
    page.getByRole('row', { name: new RegExp(`Case supplier ${stamp}`) }).getByText('Inactive'),
  ).toBeVisible();
});

test('TC-MD-06: the seeded items are found by a Bangla word', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  await link(page, 'Items').click();
  const search = page.getByRole('searchbox', { name: /Search SKU/ });
  await search.fill('কাগজ');
  await search.press('Enter');
  await expect(page.getByRole('row').nth(1)).toContainText('কাগজ');
  expect(await page.getByRole('row').count()).toBeGreaterThan(2);
});

test('TC-IMP-04: the exported items are imported back and nothing changes', async ({ page }) => {
  test.setTimeout(180_000);
  await signInAs(page, 'orgadmin');
  await page.goto('/admin/imports');
  await page.getByLabel('What do you want to import?').click();
  await page.locator('.ant-select-item-option', { hasText: 'Items' }).click();
  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export the current data' }).click();
  const file = await download;
  const path = await file.path();
  await page.locator('input[type=file]').setInputFiles(path);
  await page.getByRole('button', { name: 'Upload and check' }).click();
  await expect(page.getByText('The check is done and nothing was saved.')).toBeVisible({
    timeout: 120_000,
  });
  // no new, changed or wrong row: the counts say so and there is nothing to import
  const stat = (name: string) =>
    page.locator('.ant-statistic', { hasText: name }).locator('.ant-statistic-content-value');
  await expect(stat('New')).toHaveText('0');
  await expect(stat('Changed')).toHaveText('0');
  await expect(stat('Errors')).toHaveText('0');
  await expect(page.getByRole('button', { name: 'Import now' })).toBeDisabled();
  await page.getByRole('button', { name: 'Discard' }).click();
});

test('TC-IMP-06: the Bangla import screen renders Bangla and lists the earlier imports', async ({
  page,
}) => {
  await signInAs(page, 'orgadmin');
  await page.goto('/admin/imports');
  await page.getByRole('button', { name: 'বাং', exact: true }).click();
  try {
    await expect(page.getByRole('heading', { name: 'এক্সেল ইম্পোর্ট / এক্সপোর্ট' })).toBeVisible();
    await expect(page.getByText('আগের ইম্পোর্ট')).toBeVisible();
  } finally {
    await page.getByRole('button', { name: 'EN', exact: true }).click();
    await page.waitForTimeout(1500);
  }
});
