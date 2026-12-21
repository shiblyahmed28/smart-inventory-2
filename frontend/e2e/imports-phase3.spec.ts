import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';
import { demoCredentials } from './demo-users';

// Sub-phase 3.5: Excel / CSV import with a dry-run check, against the seeded demo.
async function signInAs(page: Page, username: string) {
  const { user, password } = demoCredentials(username);
  await page.goto('/');
  await page.waitForURL(/\/auth\/realms\/smart-inventory\//);
  await page.locator('#username').fill(user);
  await page.locator('#password').fill(password);
  await page.locator('#kc-login').click();
  await expect(page.getByRole('complementary')).toBeVisible();
}

async function upload(page: Page, name: string, csv: string) {
  await page.getByLabel('What do you want to import?').click();
  await page.locator('.ant-select-item-option', { hasText: 'Units of measure' }).click();
  await page.locator('input[type=file]').setInputFiles({
    name,
    mimeType: 'text/csv',
    buffer: Buffer.from(csv, 'utf-8'),
  });
  await page.getByRole('button', { name: 'Upload and check' }).click();
}

test('a file is checked first, imported on confirmation, and importing it again changes nothing', async ({
  page,
}) => {
  const code = `E${Date.now().toString(36).toUpperCase()}`; // never one an earlier run made
  const csv = `code,name_en,uom_class\n${code},E2E unit ${code},COUNT\n`;
  await signInAs(page, 'orgadmin');
  await page.getByRole('complementary').getByRole('link', { name: 'Items', exact: true }).click();
  await page.getByRole('button', { name: 'Import from Excel' }).click();
  await expect(page.getByRole('heading', { name: 'Excel import / export' })).toBeVisible();

  // the check writes nothing: the preview shows one new row and the unit does not exist yet
  await upload(page, `units-${code}.csv`, csv);
  await expect(page.getByText('The check is done and nothing was saved.')).toBeVisible();
  await expect(page.getByRole('cell', { name: 'New', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Import now' }).click();
  await expect(page.getByText('The import is finished.')).toBeVisible({ timeout: 30000 });
  await expect(page.getByRole('cell', { name: `units-${code}.csv` })).toBeVisible();

  // the same file again: a warning, nothing new, and nothing to import
  await page.getByRole('button', { name: 'Start another import' }).click();
  await upload(page, `units-${code}.csv`, csv);
  await expect(page.getByText('This exact file was already imported.')).toBeVisible();
  await expect(page.getByRole('cell', { name: 'No change', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Import now' })).toBeDisabled();
});

test('a file with a wrong row cannot be imported and says which cell is wrong', async ({
  page,
}) => {
  await signInAs(page, 'orgadmin');
  await page.goto('/admin/imports');
  await upload(page, 'bad-units.csv', 'code,name_en,uom_class\nBAD1,,NOT_A_CLASS\n');
  await expect(page.getByText(/Some rows have errors/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Import now' })).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Download the error file' })).toBeVisible();
  await expect(page.getByText(/Choose one of/)).toBeVisible();
});

test('the phase 3 screens fit a 360 px phone in every theme and both languages', async ({
  page,
}) => {
  test.setTimeout(300_000);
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
    '/items',
    '/items/new',
    '/units',
    '/categories',
    '/item-types',
    '/brands',
    '/manufacturers',
    '/suppliers',
    '/parties',
    '/admin/custom-fields',
    '/admin/setup',
    '/admin/imports',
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
    await page.screenshot({ path: 'test-results/phase3-imports-360-bn.png', fullPage: true });
  } finally {
    // both choices are saved on the server for this demo user
    await page.getByRole('button', { name: 'EN', exact: true }).click();
    await theme('classic');
    await page.waitForTimeout(1500);
  }
});
