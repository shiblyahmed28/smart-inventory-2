import { expect, test } from '@playwright/test';
import type { APIRequestContext, Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { demoCredentials } from './demo-users';

// Sub-phase 1.5: an administrator creates a user -> the sign-in service e-mails a link (Mailpit) -> the user sets a
// password and signs in -> the administrator assigns a role -> the new user's menu changes.
const MAILPIT = process.env.MAILPIT_URL ?? 'http://localhost:18025';

async function signIn(page: Page, username: string, password: string) {
  await page.goto('/');
  await page.waitForURL(/\/auth\/realms\/smart-inventory\//);
  await page.locator('#username').fill(username);
  await page.locator('#password').fill(password);
  await page.locator('#kc-login').click();
  await expect(page.getByRole('complementary')).toBeVisible();
}

async function emailLink(request: APIRequestContext, to: string): Promise<string> {
  for (let attempt = 0; attempt < 30; attempt++) {
    const found = await request.get(`${MAILPIT}/api/v1/search`, { params: { query: `to:${to}` } });
    const messages = (await found.json()).messages ?? [];
    if (messages.length > 0) {
      const message = await (
        await request.get(`${MAILPIT}/api/v1/message/${messages[0].ID}`)
      ).json();
      const link = /https?:\/\/[^\s"'<>]+action-token[^\s"'<>]*/.exec(
        `${message.HTML} ${message.Text}`,
      );
      if (link) return link[0].replace(/&amp;/g, '&');
    }
    await new Promise((r) => setTimeout(r, 1000));
  }
  throw new Error(`No e-mail with a link arrived in Mailpit for ${to}`);
}

test('admin creates a user, the user sets a password and signs in, a role changes their menu', async ({
  page,
  browser,
  request,
}) => {
  test.setTimeout(120_000);
  const suffix = randomBytes(3).toString('hex');
  const username = `e2e${suffix}`;
  const email = `${username}@demo.invalid`;
  const password = `Pw-${randomBytes(9).toString('hex')}!`; // generated for this run only
  const admin = demoCredentials('orgadmin');

  // --- the administrator creates the user
  await signIn(page, admin.user, admin.password);
  await page.getByRole('link', { name: 'Users' }).click();
  await expect(page.getByRole('heading', { name: 'Users' })).toBeVisible();
  await page.getByRole('button', { name: 'New user' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Username', { exact: true }).fill(username);
  await dialog.getByLabel('Full name').fill(`E2E ${suffix}`);
  await dialog.getByLabel('E-mail', { exact: true }).fill(email);
  await dialog.getByRole('button', { name: 'Create' }).click();
  await expect(dialog).toBeHidden();
  await page.getByRole('searchbox', { name: /Search by name/ }).fill(username);
  await page.getByRole('searchbox', { name: /Search by name/ }).press('Enter');
  await expect(page.getByRole('cell', { name: username, exact: true })).toBeVisible();

  // --- the reset e-mail reaches Mailpit; the user sets a password
  const link = await emailLink(request, email);
  const userContext = await browser.newContext();
  const userPage = await userContext.newPage();
  await userPage.goto(link);
  const proceed = userPage.getByRole('link', { name: /click here to proceed/i });
  if (await proceed.isVisible().catch(() => false)) await proceed.click();
  await userPage.locator('#password-new').fill(password);
  await userPage.locator('#password-confirm').fill(password);
  await userPage.locator('input[type=submit], button[type=submit]').first().click();

  // --- the user signs in: no administration links yet
  await userPage.context().clearCookies();
  await signIn(userPage, username, password);
  await expect(userPage.getByRole('link', { name: 'Dashboard' })).toBeVisible();
  await expect(userPage.getByRole('link', { name: 'Users' })).toHaveCount(0);

  // --- the administrator assigns a role
  await page.getByRole('cell', { name: username, exact: true }).click();
  await page.getByRole('tab', { name: 'Roles' }).click();
  await page.getByRole('button', { name: 'Assign a role' }).click();
  const assign = page.getByRole('dialog');
  await assign.getByRole('combobox', { name: 'Role' }).click();
  await page.getByTitle('Store In-Charge').click();
  await assign.getByRole('button', { name: 'Assign' }).click();
  await expect(page.getByRole('cell', { name: 'STORE_INCHARGE' })).toBeVisible();

  // --- the user's menu now has Users (their permissions come from the server, checked again by the API)
  await userPage.reload();
  await expect(userPage.getByRole('link', { name: 'Users' })).toBeVisible();
  await userPage.getByRole('link', { name: 'Users' }).click();
  await expect(userPage.getByRole('heading', { name: 'Users' })).toBeVisible();
  await userContext.close();
});

test('the shell shows the organization and the admin screens fit a 360 px phone in every theme', async ({
  page,
}) => {
  const admin = demoCredentials('orgadmin');
  await signIn(page, admin.user, admin.password);
  await expect(page.getByTestId('org-switcher')).toContainText('SPECTRUM-DEMO');
  await page.setViewportSize({ width: 360, height: 740 });
  for (const path of [
    '/admin/users',
    '/admin/employees',
    '/admin/roles',
    '/admin/org-units',
    '/preferences',
  ]) {
    for (const theme of ['classic', 'light', 'dark', 'green']) {
      await page.evaluate((id) => localStorage.setItem('si-theme', id), theme);
      await page.goto(path);
      await expect(page.getByRole('main').getByRole('heading').first()).toBeVisible();
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - window.innerWidth,
      );
      expect(overflow, `${path} in ${theme} scrolls sideways`).toBeLessThanOrEqual(0);
    }
  }
  await page.screenshot({ path: 'test-results/preferences-360.png', fullPage: true });
});
