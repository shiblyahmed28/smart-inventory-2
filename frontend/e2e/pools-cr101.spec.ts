import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';
import { demoCredentials } from './demo-users';
import { postStock } from './stock-helpers';

// CR-101: nothing new shows with the defaults only; with a second pool, stock moves to it and back. The ledger keeps
// the two moves; the pool is deactivated at the end, so the other screens look as before.
const shots = process.env.E2E_SHOTS;

async function signInAs(page: Page, username: string) {
  const { user, password } = demoCredentials(username);
  await page.goto('/');
  await page.waitForURL(/\/auth\/realms\/smart-inventory\//);
  await page.locator('#username').fill(user);
  await page.locator('#password').fill(password);
  await page.locator('#kc-login').click();
  await expect(page.getByRole('complementary')).toBeVisible();
  await page.getByRole('button', { name: 'EN', exact: true }).click();
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
}

const option = (page: Page, text: string | RegExp) =>
  page.locator('.ant-select-dropdown:visible .ant-select-item-option', { hasText: text }).first();

async function pick(page: Page, label: string, text: string) {
  await page.getByLabel(label, { exact: true }).click();
  await option(page, text).click();
  // the next list may hold the same option: wait until this one is gone
  await expect(page.locator('.ant-select-dropdown:visible')).toHaveCount(0);
}

const shot = async (page: Page, name: string) => {
  if (shots) await page.screenshot({ path: `${shots}/${name}.png`, fullPage: true });
};

const table = (page: Page) => page.getByRole('table', { name: 'Stock enquiry' });

async function searchStock(page: Page, sku: string) {
  await page.goto('/stock');
  await page.getByPlaceholder('Search item, SKU or name').fill(sku);
  await page.keyboard.press('Enter');
  await expect(table(page).getByText(sku).first()).toBeVisible();
}

test.use({ actionTimeout: 10_000 });

test('a second pool brings the pool screens, and stock moves into it and back', async ({
  page,
}) => {
  test.setTimeout(240_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const stock = postStock();
  const sku = stock.bulk.sku;
  const pool = `Petty ${stock.stamp}`;
  await signInAs(page, 'orgadmin');
  const sidebar = page.getByRole('complementary');

  // defaults only: no column and no menu entry
  await searchStock(page, sku);
  await expect(table(page).getByRole('columnheader', { name: 'Pool' })).toHaveCount(0);
  await expect(sidebar.getByRole('link', { name: 'Pool moves' })).toHaveCount(0);
  await shot(page, 'stock-defaults');

  await page.goto('/stock-pools');
  await page.getByRole('button', { name: 'New pool' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Code').fill(`P${stock.stamp}`);
  await dialog.getByLabel('Name (English)').fill(pool);
  await dialog.getByRole('button', { name: /Save|Create/ }).click();
  await expect(page.getByRole('cell', { name: pool })).toBeVisible();
  await shot(page, 'pools');

  try {
    await page.goto('/pool-moves');
    await page.getByRole('button', { name: 'New pool move' }).click();
    const move = async (from: string | null, to: string) => {
      await pick(page, 'Warehouse', 'Central Store');
      await page.getByLabel('Item', { exact: true }).fill(sku);
      await option(page, sku).click();
      await page.getByLabel('Location', { exact: true }).fill(stock.place);
      await page.locator('.ant-select-tree-title', { hasText: stock.place }).click();
      if (from) await pick(page, 'Pool', from);
      await pick(page, 'New pool', to);
      await page.getByRole('textbox', { name: 'Quantity' }).fill('200');
      await shot(page, `move-${to.split(' ')[0]}`);
      await page.getByRole('button', { name: 'Post', exact: true }).click();
      await expect(page.getByRole('heading', { name: /^PMV-/ })).toBeVisible();
    };
    await move(null, pool);
    await expect(
      page.getByRole('cell', { name: `GENERAL → P${stock.stamp}`.toUpperCase() }),
    ).toBeVisible();
    await shot(page, 'move-posted');

    await searchStock(page, sku);
    await expect(table(page).getByRole('columnheader', { name: 'Pool' })).toBeVisible();
    await expect(table(page).getByRole('columnheader', { name: 'Grade' })).toHaveCount(0);
    await expect(table(page).locator('tbody')).toContainText('1,300');
    await expect(table(page).locator('tbody')).toContainText('200');
    await shot(page, 'stock-two-pools');

    // the new screens in every theme at 360 px, then in Bangla
    const open = async (path: string) => {
      await page.evaluate((to) => {
        history.pushState({}, '', to);
        dispatchEvent(new PopStateEvent('popstate'));
      }, path);
      await expect(page.getByRole('main').getByRole('heading').first()).toBeVisible();
      await page.waitForLoadState('networkidle');
    };
    const fits = async (path: string, where: string) =>
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth),
        `${path} in ${where} scrolls sideways`,
      ).toBeLessThanOrEqual(0);
    const theme = async (id: string) => {
      await page.setViewportSize({ width: 1280, height: 800 });
      await page.locator(`[data-theme-id="${id}"]`).click();
      await expect(page.locator('html')).toHaveAttribute('data-theme', id);
      await page.setViewportSize({ width: 360, height: 740 });
    };
    const paths = [
      '/stock-pools',
      '/stock-grades',
      '/pool-moves',
      '/pool-moves/new',
      '/stock',
      '/opening-stock',
      `/items/${stock.bulk.id}?tab=pools`,
    ];
    try {
      for (const id of ['light', 'dark', 'green', 'classic']) {
        await theme(id);
        for (const path of paths) {
          await open(path);
          await fits(path, id);
          await shot(page, `${id}-${path.replace(/\W+/g, '_').slice(0, 16)}`);
        }
      }
      await page.getByRole('button', { name: 'বাং', exact: true }).click();
      for (const path of paths) {
        await open(path);
        await fits(path, 'Bangla');
        await shot(page, `bn-${path.replace(/\W+/g, '_').slice(0, 16)}`);
      }
    } finally {
      await page.getByRole('button', { name: 'EN', exact: true }).click();
      await theme('classic');
      await page.setViewportSize({ width: 1280, height: 800 });
      await page.waitForTimeout(1500); // both choices are saved on the server
    }

    await page.goto('/pool-moves/new');
    await move(pool, 'General');
    await searchStock(page, sku);
    await expect(table(page).locator('tbody')).toContainText('1,500');
  } finally {
    await page.goto('/stock-pools');
    const row = page.getByRole('row', { name: new RegExp(pool) });
    await row.getByRole('button', { name: 'Deactivate' }).click();
    await expect(row.getByRole('button', { name: 'Reactivate' })).toBeVisible();
  }
  await searchStock(page, sku);
  await expect(table(page).getByRole('columnheader', { name: 'Pool' })).toHaveCount(0);
  expect(errors).toEqual([]);
});
