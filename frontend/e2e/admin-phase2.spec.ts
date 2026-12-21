import { expect, test } from '@playwright/test';
import type { APIRequestContext, Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { demoCredentials } from './demo-users';

// Sub-phase 2.4: the screens over audit, sessions, Master Settings and notifications, against the seeded demo.
const MAILPIT = process.env.MAILPIT_URL ?? 'http://localhost:18025';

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
const link = (page: Page, name: string) => nav(page).getByRole('link', { name, exact: true });

async function mailCount(request: APIRequestContext, to: string): Promise<number> {
  const found = await request.get(`${MAILPIT}/api/v1/search`, { params: { query: `to:${to}` } });
  return ((await found.json()).messages ?? []).length;
}

test('a setting changed at organization level shows its new source and takes effect', async ({
  page,
}) => {
  await signInAs(page, 'orgadmin');
  await link(page, 'Master Settings').click();
  const row = page.getByTestId('setting-org.date_format');
  await expect(row).toBeVisible();
  const reset = row.getByRole('button', { name: 'Reset to inherited' });
  // a previous run that died half way may have left the value set
  if (await reset.isVisible()) await reset.click();
  await expect(row.getByTestId('setting-source')).toHaveText('Product default');

  await row.locator('.ant-select').click();
  await page.getByTitle('YYYY-MM-DD').click();
  await row.getByRole('button', { name: 'Save' }).click();
  try {
    await expect(row.getByTestId('setting-source')).toHaveText('Set at Organization');
    // it takes effect: the audit log now prints its dates in that format, starting with this very change
    await link(page, 'Audit log').click();
    await expect(
      page.getByRole('cell', { name: /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/ }).first(),
    ).toBeVisible();
  } finally {
    await link(page, 'Master Settings').click();
    await row.getByRole('button', { name: 'Reset to inherited' }).click();
    await expect(row.getByTestId('setting-source')).toHaveText('Product default');
  }
  await link(page, 'Audit log').click();
  await expect(
    page.getByRole('cell', { name: /^\d{2}\/\d{2}\/\d{4} \d{2}:\d{2}$/ }).first(),
  ).toBeVisible();
});

test('"Send test email" reports success and the message is in Mailpit', async ({
  page,
  request,
}) => {
  const to = `e2e-${randomBytes(4).toString('hex')}@demo.invalid`;
  expect(await mailCount(request, to)).toBe(0);
  await signInAs(page, 'orgadmin');
  await link(page, 'Master Settings').click();
  await page.getByRole('navigation', { name: 'Settings sections' }).getByText('E-mail').click();
  await page.getByLabel('Send to (empty: your own address)').fill(to);
  await page.getByRole('button', { name: 'Send test email' }).click();
  await expect(page.getByText('The test e-mail was sent.')).toBeVisible();
  await expect.poll(() => mailCount(request, to), { timeout: 15_000 }).toBe(1);
});

test('force logout by an administrator signs the other browser out', async ({ page, browser }) => {
  test.setTimeout(90_000);
  const otherContext = await browser.newContext();
  const other = await otherContext.newPage();
  try {
    await signInAs(other, 'abul');
    await expect(link(other, 'Dashboard')).toBeVisible();

    await signInAs(page, 'orgadmin');
    await link(page, 'Sessions').click();
    // newest first, so the first row of this person is the browser opened above
    const row = page.getByRole('row').filter({ hasText: 'abul' }).first();
    await row.getByRole('button', { name: 'Force logout' }).click();
    const dialog = page.getByRole('dialog');
    await dialog.getByRole('textbox').fill('abul');
    await dialog.getByRole('button', { name: 'Force logout' }).click();
    await expect(dialog).toBeHidden();

    // no reload: the next thing that browser asks the API for is refused, and it lands on the sign-in form
    await other.getByRole('button', { name: 'Notifications' }).click();
    await other.waitForURL(/\/auth\/realms\/smart-inventory\//, { timeout: 30_000 });
    await expect(other.locator('#username')).toBeVisible();
    // the administrator's own session is untouched
    await link(page, 'Audit log').click();
    await expect(page.getByRole('heading', { name: 'Audit log' })).toBeVisible();
  } finally {
    await otherContext.close();
  }
});

const PIXEL = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg==',
  'base64',
); // a 1 x 1 PNG

test('an uploaded image becomes the logo in the sidebar, and removing it brings the mark back', async ({
  page,
}) => {
  await signInAs(page, 'orgadmin');
  await page.goto('/admin/organization');
  const remove = page.getByRole('button', { name: 'Remove logo' });
  if (await remove.isVisible().catch(() => false)) await remove.click();
  await expect(page.getByTestId('shell-logo')).toHaveCount(0);
  try {
    await page
      .getByTestId('logo-input')
      .setInputFiles({ name: 'logo.png', mimeType: 'image/png', buffer: PIXEL });
    await expect(page.getByTestId('shell-logo')).toBeVisible();
    await expect(page.getByRole('img', { name: 'Organization logo' })).toBeVisible();
    // every page of the shell shows it, not only this one
    await page.getByRole('complementary').getByRole('link', { name: 'Users', exact: true }).click();
    await expect(page.getByTestId('shell-logo')).toBeVisible();
    // the image is decoded by the browser, so it is really served
    expect(
      await page.getByTestId('shell-logo').evaluate((img: HTMLImageElement) => img.naturalWidth),
    ).toBe(1);
  } finally {
    await page.goto('/admin/organization');
    await page.getByRole('button', { name: 'Remove logo' }).click();
    await expect(page.getByTestId('shell-logo')).toHaveCount(0);
  }
});

test('the phase 2 screens fit a 360 px phone in every theme and both languages', async ({
  page,
}) => {
  test.setTimeout(240_000);
  await signInAs(page, 'orgadmin');
  // client-side navigation: a reload would sign in again and drop the theme chosen in this page
  const open = async (path: string) => {
    await page.evaluate((to) => {
      history.pushState({}, '', to);
      dispatchEvent(new PopStateEvent('popstate'));
    }, path);
    await expect(page).toHaveURL(new RegExp(`${path}$`));
    await expect(page.getByRole('main').getByRole('heading').first()).toBeVisible();
  };
  const overflow = () =>
    page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  const theme = async (id: string) => {
    await page.setViewportSize({ width: 1280, height: 800 }); // the switcher is in the sidebar
    await page.locator(`[data-theme-id="${id}"]`).click();
    await expect(page.locator('html')).toHaveAttribute('data-theme', id);
    await page.setViewportSize({ width: 360, height: 740 });
  };
  const paths = [
    '/admin/audit',
    '/admin/logins',
    '/admin/sessions',
    '/admin/settings',
    '/admin/settings/modules',
    '/admin/settings/numbering',
    '/admin/settings/terminology',
    '/admin/settings/email',
    '/admin/notifications/rules',
    '/admin/organization',
    '/notifications',
    '/me/sessions',
    '/me/logins',
  ];
  try {
    for (const id of ['light', 'dark', 'green', 'classic']) {
      await theme(id);
      for (const path of paths) {
        await open(path);
        expect(await overflow(), `${path} in ${id} scrolls sideways`).toBeLessThanOrEqual(0);
      }
    }
    await page.getByRole('button', { name: 'বাং', exact: true }).click();
    for (const path of paths) {
      await open(path);
      await expect(page.getByRole('main').getByRole('heading').first()).toContainText(/[ঀ-৿]/);
      expect(await overflow(), `${path} in bn scrolls sideways`).toBeLessThanOrEqual(0);
    }
  } finally {
    // both choices are saved on the server for this demo user
    await page.getByRole('button', { name: 'EN', exact: true }).click();
    await theme('classic');
    await page.waitForTimeout(1500);
  }
});
