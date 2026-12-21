import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';
import { demoCredentials } from './demo-users';

// The screens added for things the API already did: entitlement limits, report access and a role's default dashboard.

test.use({ actionTimeout: 10_000 });

const overflow = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);

async function signIn(page: Page) {
  const { user, password } = demoCredentials('orgadmin');
  await page.goto('/');
  await page.waitForURL(/\/auth\/realms\/smart-inventory\//);
  await page.locator('#username').fill(user);
  await page.locator('#password').fill(password);
  await page.locator('#kc-login').click();
  await expect(page.getByRole('complementary')).toBeVisible();
  await page.getByRole('button', { name: 'EN', exact: true }).click();
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
}

async function walk(page: Page, name: string) {
  for (const theme of [0, 1, 2, 3]) {
    await page.locator('.theme-box .swatch').nth(theme).click();
    await page.waitForTimeout(800); // colours fade in
    await page.screenshot({ path: `test-results/${name}-theme-${theme}.png`, fullPage: true });
  }
  await page.locator('.theme-box .swatch').nth(0).click();
  await page.getByRole('button', { name: 'বাং', exact: true }).click();
  await expect(page.locator('html')).toHaveAttribute('lang', 'bn');
  await page.setViewportSize({ width: 360, height: 800 });
  await page.waitForTimeout(600);
  expect(await overflow(page), name).toBeLessThanOrEqual(0);
  await page.screenshot({ path: `test-results/${name}-bn-360.png`, fullPage: true });
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.getByRole('button', { name: 'EN', exact: true }).click();
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
}

test('an entitlement limit is added, changed and switched off', async ({ page }) => {
  test.setTimeout(120_000);
  await signIn(page);
  const designation = `E2E ${Date.now()}`;
  await page.goto('/admin/entitlements');
  await expect(page.getByRole('heading', { name: 'Entitlement limits' })).toBeVisible();
  await page.getByRole('button', { name: 'Add limit' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('For whom').click();
  await page.getByTitle('Designation', { exact: true }).click();
  await dialog.getByRole('textbox', { name: 'Designation' }).fill(designation);
  await dialog.getByRole('combobox', { name: 'Item' }).fill('PAP-00001');
  await page.locator('.ant-select-item-option', { hasText: 'PAP-00001' }).first().click();
  await dialog.getByRole('textbox', { name: 'Quantity in the period' }).fill('3');
  await dialog.getByRole('button', { name: 'Save' }).click();
  await expect(dialog).toBeHidden();
  const row = page.getByRole('row', { name: new RegExp(designation) });
  await expect(row).toContainText('PAP-00001');

  await row.getByRole('button', { name: 'Edit' }).click();
  await dialog.getByRole('textbox', { name: 'Quantity in the period' }).fill('4');
  await dialog.getByRole('button', { name: 'Save' }).click();
  await expect(dialog).toBeHidden();
  await expect(row.getByRole('cell', { name: '4', exact: true })).toBeVisible();
  await walk(page, 'entitlements');
  await row.getByRole('switch').click();
  await expect(row.getByRole('switch')).not.toBeChecked();
});

test('report access and a role default dashboard are set from their screens', async ({ page }) => {
  test.setTimeout(120_000);
  await signIn(page);
  await page.goto('/reports/run/stock_balance');
  await page.getByRole('button', { name: 'Who may use it' }).click();
  const box = page.getByRole('dialog').getByRole('checkbox', { name: 'Auditor: CSV' });
  const before = await box.isChecked();
  await box.click();
  await expect(box).toBeChecked({ checked: !before });
  await box.click(); // as it was
  await expect(box).toBeChecked({ checked: before });
  await page.getByRole('dialog').getByRole('button', { name: 'Close' }).click();

  await page.getByRole('link', { name: 'Dashboard' }).click();
  await page.getByRole('button', { name: 'Edit layout' }).click();
  await page.getByRole('button', { name: 'Save as a role’s default' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('combobox', { name: 'Role' }).click();
  await page.locator('.ant-select-item-option', { hasText: 'Auditor' }).first().click();
  await dialog.getByRole('button', { name: /Save|OK/ }).click();
  await expect(page.getByText('Saved as the role’s default')).toBeVisible();
});
