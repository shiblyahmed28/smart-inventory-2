import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { demoCredentials } from './demo-users';

// Sub-phase 8.6: the header search and the monthly snapshots, on the running stack.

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

const box = (page: Page) => page.getByRole('combobox', { name: 'Search', exact: true });

const option = (page: Page, text: string) =>
  page.locator('.ant-select-item-option', { hasText: text }).first();

test.describe.configure({ mode: 'serial' });

test.beforeAll(() => {
  // a finished month to look at; a month that already has its snapshot is left alone
  const month = new Date();
  month.setUTCDate(0);
  execFileSync(
    'docker',
    [
      ...'compose exec -T backend python manage.py backfill_snapshots --org SPECTRUM-DEMO --from'.split(
        ' ',
      ),
      month.toISOString().slice(0, 7),
    ],
    { cwd: '..', stdio: 'pipe' },
  );
});

test('the header search is worked from the keyboard', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  await box(page).fill('CAB-000');
  await expect(option(page, 'CAB-000')).toBeVisible();
  await page.screenshot({ path: 'test-results/search-results.png' });
  await box(page).press('ArrowDown');
  await box(page).press('Enter');
  await expect(page).toHaveURL(/\/items\/[0-9a-f-]+$/);

  await box(page).fill('RCV-');
  await expect(option(page, 'RCV-')).toBeVisible();
  await box(page).press('Enter');
  await expect(page).toHaveURL(/\/(stock-in|stock\/transactions)\/[0-9a-f-]+$/);

  await box(page).fill('no such thing anywhere');
  await expect(page.getByText('Nothing found')).toBeVisible();
  await box(page).press('Escape');
});

test('monthly snapshots: the list, its lines and the statement', async ({ page }) => {
  await signInAs(page, 'mgmt');
  await page.getByRole('link', { name: 'Reports', exact: true }).click();
  await page.getByRole('tab', { name: 'Monthly snapshots' }).click();
  await expect(page.getByRole('button', { name: 'View lines' }).first()).toBeVisible();
  await page.screenshot({ path: 'test-results/snapshots.png' });
  await page.getByRole('button', { name: 'View lines' }).first().click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await page.getByRole('dialog').getByRole('button', { name: 'Close' }).click();
  const wait = page.waitForEvent('download');
  await page.getByRole('button', { name: 'PDF', exact: true }).first().click();
  const got = await wait;
  expect(got.suggestedFilename()).toMatch(/^stock-statement-\d{4}-\d{2}\.pdf$/);
  expect(
    readFileSync(await got.path())
      .subarray(0, 4)
      .toString(),
  ).toBe('%PDF');
});

test('both on a phone, in Bangla and every theme', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  await page.goto('/reports/snapshots');
  for (const theme of ['Light', 'Dark', 'Green', 'Classic']) {
    await page.getByRole('button', { name: theme, exact: true }).click();
    await box(page).fill('CAB-000');
    await expect(page.locator('.ant-select-item-option').first()).toBeVisible();
    await page.screenshot({ path: `test-results/search-${theme}.png` });
    await box(page).press('Escape');
    await box(page).fill('');
  }
  await page.getByRole('button', { name: 'বাং', exact: true }).click();
  try {
    await page.setViewportSize({ width: 360, height: 740 });
    await expect(page.getByRole('complementary')).not.toBeInViewport();
    expect(await overflow(page)).toBeLessThanOrEqual(0);
    await page.getByRole('button', { name: 'খুঁজুন', exact: true }).click();
    await page.locator('.search input').fill('CAB-000');
    await expect(page.locator('.ant-select-item-option').first()).toBeVisible();
    await page.screenshot({ path: 'test-results/search-360-bn.png' });
    expect(await overflow(page)).toBeLessThanOrEqual(0);
    await page.locator('.ant-select-item-option').first().click();
    await expect(page).toHaveURL(/\/items\//);
  } finally {
    await page.setViewportSize({ width: 1280, height: 720 });
    await page.getByRole('button', { name: 'EN', exact: true }).click();
  }
});

test('TC-SCOPE-04: another organization finds nothing of Spectrum', async ({ page }) => {
  await signInAs(page, 'demo2admin');
  // a receipt number and a site code that only Spectrum Demo has
  for (const term of ['RCV-', 'A-01-R2-S3']) {
    await box(page).fill(term);
    await expect(page.getByText('Nothing found')).toBeVisible();
    await box(page).press('Escape');
    await box(page).fill('');
  }
});
