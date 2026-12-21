import { expect, test } from '@playwright/test';
import type { Browser, Page } from '@playwright/test';
import { randomInt } from 'node:crypto';
import { demoCredentials } from './demo-users';
import { findWarehouse, openWarehouse } from './warehouse-helpers';

// Sub-phase 4.3: warehouse screens, against the seeded demo (WH-A, WH-B, WH-C).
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

async function signedInContext(browser: Browser, username: string) {
  const context = await browser.newContext();
  const page = await context.newPage();
  await signInAs(page, username);
  return { context, page };
}

test('a warehouse is created and 50 locations are added through the bulk dialog', async ({
  page,
}) => {
  const stamp = randomInt(1000, 9999);
  const code = `E2E-${stamp}`;
  await signInAs(page, 'orgadmin');
  await link(page, 'Warehouses').click();
  await page.getByRole('button', { name: 'New warehouse' }).click();
  const form = page.getByRole('dialog');
  await form.getByLabel('Code').fill(code);
  await form.getByLabel('Name (English)').fill(`E2E store ${stamp}`);
  await form.getByRole('button', { name: 'Save' }).click();

  // the new warehouse's page opens on the Locations tab: only its system places so far
  await expect(page.getByRole('heading', { name: new RegExp(code) })).toBeVisible();
  await expect(page.getByText('No locations yet')).toBeVisible();

  await page.getByRole('button', { name: 'Add many' }).click();
  const bulk = page.getByRole('dialog');
  await bulk.getByLabel('Prefix').fill('Z');
  await bulk.getByLabel('To', { exact: true }).fill('50');
  await bulk.getByLabel('Digits (zero padding)').fill('2');
  await bulk.getByRole('button', { name: 'Check' }).click();
  await expect(bulk.getByText('50 locations would be created.')).toBeVisible();
  await bulk.getByRole('button', { name: 'Create' }).click();
  await expect(bulk.getByText('50 locations created.')).toBeVisible();
  await bulk.getByRole('button', { name: 'Close' }).first().click();

  // the tree has them (and the system places), and the list says 50
  await expect(page.getByRole('tree').getByText('Z50')).toBeVisible();
  await page.getByRole('link', { name: 'All warehouses' }).click();
  await expect(await findWarehouse(page, code)).toContainText('50');

  // clean up: a warehouse is deactivated, never deleted
  await (await findWarehouse(page, code)).getByRole('button', { name: 'Open' }).click();
  await page.getByRole('button', { name: 'Deactivate' }).click();
  await expect(page.getByRole('button', { name: 'Reactivate' })).toBeVisible();
});

test('a store keeper sees only their own warehouse and gets "not found" for another', async ({
  browser,
}) => {
  // orgadmin reads the address of WH-B, which Abul must not be able to open
  const admin = await signedInContext(browser, 'orgadmin');
  await openWarehouse(admin.page, 'WH-B');
  const otherWarehouse = new URL(admin.page.url()).pathname;
  await admin.context.close();

  const abul = await signedInContext(browser, 'abul');
  await link(abul.page, 'Warehouses').click();
  // the dashboard it leaves has rows naming WH-A too
  await expect(abul.page.getByRole('heading', { name: 'Warehouses', level: 1 })).toBeVisible();
  await expect(abul.page.getByRole('row', { name: /WH-A/ })).toBeVisible();
  await expect(abul.page.getByRole('row', { name: /WH-B/ })).toHaveCount(0);
  await expect(abul.page.getByRole('row', { name: /WH-C/ })).toHaveCount(0);
  await abul.page.goto(otherWarehouse);
  await expect(abul.page.getByText('Warehouse not found')).toBeVisible();
  // a store keeper cannot create or edit
  await abul.page.goto('/warehouses');
  await expect(abul.page.getByRole('button', { name: 'New warehouse' })).toHaveCount(0);
  await abul.context.close();
});

test('the Team tab shows the people the role assignments put in WH-A', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  await openWarehouse(page, 'WH-A');
  await page.getByRole('tab', { name: 'Team' }).click();
  for (const person of ['abul', 'moinal', 'sumi', 'nazrul', 'guard'])
    await expect(page.getByRole('cell', { name: new RegExp(person) })).toBeVisible();
  // nobody of WH-B only
  await expect(page.getByRole('cell', { name: /hossain/ })).toHaveCount(0);
});
