import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';
import { demoCredentials } from './demo-users';

// Sub-phase 1.6: the repeatable manual cases of docs/MANUALS.md (TC-ORG, TC-USR, TC-RBAC) against the seeded demo.
async function signInAs(page: Page, username: string) {
  const { user, password } = demoCredentials(username);
  await page.goto('/');
  await page.waitForURL(/\/auth\/realms\/smart-inventory\//);
  await page.locator('#username').fill(user);
  await page.locator('#password').fill(password);
  await page.locator('#kc-login').click();
  await expect(page.getByRole('complementary')).toBeVisible();
}
const nav = (page: Page) => page.getByRole('complementary');

test('TC-RBAC-01/02: a store keeper has no admin menu and is told "not allowed" on an admin URL', async ({
  page,
}) => {
  await signInAs(page, 'abul');
  // Store keepers hold their permissions per warehouse (warehouses arrive in 4.2): they may see Employees, nothing else.
  for (const name of ['Users', 'Roles'])
    await expect(nav(page).getByRole('link', { name, exact: true })).toHaveCount(0);
  await page.goto('/admin/roles');
  await expect(page.getByText('You are not allowed to open this page')).toBeVisible();
  await page.goto('/admin/users');
  await expect(page.getByText('You are not allowed to open this page')).toBeVisible();
});

test('TC-USR-01/TC-RBAC-03: the organization admin sees users, roles, sensitive marks and assignments', async ({
  page,
}) => {
  await signInAs(page, 'orgadmin');
  await nav(page).getByRole('link', { name: 'Users', exact: true }).click();
  // the list is paged and earlier runs leave e2e users behind, so look people up by search, not by position
  const search = page.getByPlaceholder(/Search by name/);
  await search.fill('nazrul');
  await search.press('Enter');
  await expect(page.getByRole('cell', { name: 'nazrul', exact: true })).toBeVisible();
  await search.fill('abul');
  await search.press('Enter');
  await expect(page.getByRole('cell', { name: 'abul', exact: true })).toBeVisible();
  await expect(page.getByRole('cell', { name: 'nazrul', exact: true })).toHaveCount(0);
  await search.fill('demo2admin');
  await search.press('Enter');
  await expect(page.getByText('demo2admin', { exact: true })).toHaveCount(0); // other organization
  await nav(page).getByRole('link', { name: 'Roles', exact: true }).click();
  await page.getByRole('button', { name: /Organization Admin/ }).click();
  await expect(page.getByRole('heading', { name: 'Organization Admin' })).toBeVisible();
  await expect(page.getByText('Sensitive').first()).toBeVisible();
  await page.getByRole('button', { name: /Store Keeper/ }).click();
  await expect(page.getByRole('heading', { name: 'Store Keeper' })).toBeVisible();
  await expect(page.getByText('abul', { exact: true })).toBeVisible(); // assignments card
});

test('TC-RBAC-04: a store in-charge with a Head Office scope sees only the users of that unit', async ({
  page,
}) => {
  await signInAs(page, 'nazrul');
  await nav(page).getByRole('link', { name: 'Users', exact: true }).click();
  await expect(page.getByRole('cell', { name: 'nazrul', exact: true })).toBeVisible();
  await expect(page.getByRole('cell', { name: 'guard', exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'New user' })).toHaveCount(0); // no create permission
});

test('TC-ORG-01/02: the second organization sees only its own users and units', async ({
  page,
}) => {
  await signInAs(page, 'demo2admin');
  await expect(page.getByTestId('org-switcher')).toContainText('DEMO-2');
  await nav(page).getByRole('link', { name: 'Users', exact: true }).click();
  await expect(page.getByRole('cell', { name: 'demo2admin', exact: true })).toBeVisible();
  await expect(page.getByRole('cell', { name: 'abul', exact: true })).toHaveCount(0);
  await nav(page).getByRole('link', { name: 'Organization units', exact: true }).click();
  await expect(page.getByText(/Head Office/)).toHaveCount(0);
});

test('TC-USR-05: preferences saved on the server survive a new browser session', async ({
  page,
  browser,
}) => {
  await signInAs(page, 'moinal');
  await page.goto('/preferences');
  await page.getByRole('radio', { name: 'Green' }).check();
  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText('Preferences saved.')).toBeVisible();
  const fresh = await browser.newContext(); // another browser: empty local storage
  const other = await fresh.newPage();
  await signInAs(other, 'moinal');
  await expect(other.locator('html')).toHaveAttribute('data-theme', 'green');
  await other.goto('/preferences');
  await other.getByRole('radio', { name: 'Classic' }).check(); // put it back
  await other.getByRole('button', { name: 'Save' }).click();
  await expect(other.getByText('Preferences saved.')).toBeVisible();
  await fresh.close();
});

test('TC-USR-06: the Bangla screens render Bangla text', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  await page.getByRole('button', { name: 'বাং', exact: true }).click();
  await page.goto('/admin/users');
  await expect(page.getByRole('heading', { name: 'ব্যবহারকারী' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'নতুন ব্যবহারকারী' })).toBeVisible();
  await page.getByRole('button', { name: 'EN', exact: true }).click();
});
