import { expect, test } from '@playwright/test';
import type { Browser, Page } from '@playwright/test';
import { randomInt } from 'node:crypto';
import { demoCredentials } from './demo-users';
import { openWarehouse } from './warehouse-helpers';

// Sub-phase 4.4: the manual cases of docs/MANUALS.md (TC-WH) that are walked live in the browser, on the seeded demo.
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

async function newWarehouse(page: Page, code: string, name: string) {
  await link(page, 'Warehouses').click();
  await page.getByRole('button', { name: 'New warehouse' }).click();
  const form = page.getByRole('dialog');
  await form.getByLabel('Code').fill(code);
  await form.getByLabel('Name (English)').fill(name);
  return form;
}

async function deactivateCurrent(page: Page) {
  // the warehouse's own button comes first (a selected place has one of its own further down)
  await page.getByRole('button', { name: 'Deactivate' }).first().click();
  await expect(page.getByRole('button', { name: 'Reactivate' })).toBeVisible();
}

test('TC-WH-01/02/06: a warehouse is added with its system places, a repeated code is refused, and it is deactivated and reactivated', async ({
  page,
}) => {
  const code = `E2E-${randomInt(100_000, 999_999)}`;
  await signInAs(page, 'orgadmin');
  const form = await newWarehouse(page, code, `Case store ${code}`);
  await form.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByRole('heading', { name: new RegExp(code) })).toBeVisible();
  // the four system places exist from the start
  for (const place of ['RECEIVING', 'QUARANTINE', 'DISPATCH', 'IN_TRANSIT']) {
    await expect(page.getByRole('tree').getByText(place, { exact: false }).first()).toBeVisible();
  }
  // the same code again is refused inside the dialog
  const again = await newWarehouse(page, code, 'Another');
  await again.getByRole('button', { name: 'Save' }).click();
  await expect(again.getByText(/already used/i)).toBeVisible();
  await again.getByRole('button', { name: 'Cancel' }).click();
  // deactivate, then reactivate: the row is never deleted
  await openWarehouse(page, code);
  await deactivateCurrent(page);
  await page.getByRole('button', { name: 'Reactivate' }).click();
  await expect(page.getByRole('button', { name: 'Deactivate' })).toBeVisible();
  await deactivateCurrent(page);
});

test('TC-WH-03/05: a location is added inside another and the Move dialog leaves out its own subtree', async ({
  page,
}) => {
  const code = `E2E-${randomInt(100_000, 999_999)}`;
  await signInAs(page, 'orgadmin');
  const form = await newWarehouse(page, code, `Case tree ${code}`);
  await form.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByRole('heading', { name: new RegExp(code) })).toBeVisible();
  const add = async (locationCode: string) => {
    await page
      .getByRole('button', { name: /^Add (location|inside selected)/ })
      .first()
      .click();
    const dialog = page.getByRole('dialog');
    await dialog.getByLabel('Code').fill(locationCode);
    await dialog.getByRole('button', { name: 'Save' }).click();
    await expect(dialog).toBeHidden();
  };
  const tree = page.getByRole('tree');
  const place = (code: string) =>
    tree.locator('.ant-tree-title').filter({ hasText: `${code} · ${code}` });
  await add('Z1'); // nothing is selected afterwards, so the next one is again a top-level place
  await add('Z2');
  await place('Z1').click();
  await add('R1'); // "Add inside selected" while Z1 is selected: the tree opens up again
  await expect(place('R1')).toBeVisible();
  // a place cannot be moved inside itself or its own child: the choice leaves out its whole subtree
  await page.getByRole('button', { name: 'Move', exact: true }).click(); // Z1 is still selected
  const move = page.getByRole('dialog');
  await move.getByLabel('Move inside').click();
  const choices = page.locator('.ant-tree-select-dropdown');
  await expect(choices.getByText('Z2')).toBeVisible();
  await expect(choices.getByText('Z1')).toHaveCount(0);
  await expect(choices.getByText('R1')).toHaveCount(0);
  await move.getByRole('button', { name: 'Cancel' }).click();
  // R1 goes to the top level
  await place('R1').click();
  await page.getByRole('button', { name: 'Move', exact: true }).click();
  const top = page.getByRole('dialog');
  await top.getByRole('button', { name: 'Move', exact: true }).click();
  await expect(top).toBeHidden();
  await deactivateCurrent(page);
});

test('TC-WH-07: a warehouse gets its own level names, and its tree uses them', async ({ page }) => {
  const code = `E2E-${randomInt(100_000, 999_999)}`;
  await signInAs(page, 'orgadmin');
  const form = await newWarehouse(page, code, `Case levels ${code}`);
  await form.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByRole('heading', { name: new RegExp(code) })).toBeVisible();
  const warehousePage = page.url();

  await page.goto('/warehouses/levels');
  await expect(page.getByRole('heading', { name: 'Location level names' })).toBeVisible();
  await page.getByLabel('Applies to').click();
  await page.keyboard.type(code);
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('Enter');
  await page.getByLabel('Level 1 name (English)').fill('Building');
  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText('Level names saved.')).toBeVisible();

  await page.goto(warehousePage);
  await expect(page.getByText(/Building › Aisle/)).toBeVisible(); // the level names above the tree
  await page
    .getByRole('button', { name: /^Add (location|inside selected)/ })
    .first()
    .click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Code').fill('B1');
  await dialog.getByRole('button', { name: 'Save' }).click();
  await page.locator('.ant-tree-title').filter({ hasText: 'B1 · B1' }).click();
  await expect(page.getByText('Building', { exact: true })).toBeVisible(); // "Level: Building"
  await deactivateCurrent(page);
});

test('TC-WH-09: an item policy is changed in its row and the row is restored', async ({ page }) => {
  await signInAs(page, 'orgadmin');
  await openWarehouse(page, 'WH-A');
  await page.getByRole('tab', { name: 'Item policies' }).click();
  const row = () => page.getByRole('row').filter({ hasText: 'A-01-R1-S1' }).first();
  await expect(row()).toBeVisible();
  const setMinimum = async (value: string) => {
    await row().getByRole('button', { name: 'Edit' }).click();
    const input = page.getByRole('spinbutton', { name: /Minimum/ }).first();
    await input.fill(value);
    await page.getByRole('button', { name: 'Save' }).first().click();
    await expect(row().getByRole('cell', { name: value, exact: true })).toBeVisible();
  };
  const before = (await row().getByRole('cell').nth(2).innerText()).trim();
  try {
    await setMinimum(String(Number(before) + 1));
  } finally {
    await setMinimum(before); // the demo data is put back
  }
});

/** The custom field list is paged and earlier runs leave deactivated fields behind: show the active warehouse ones. */
async function showActiveWarehouseFields(page: Page) {
  for (const [filter, choice] of [
    ['Applies to', 'Warehouses'],
    ['Status', 'Active'],
  ] as const) {
    await page.getByRole('combobox', { name: filter }).click();
    await page
      .locator('.ant-select-dropdown:visible .ant-select-item-option')
      .filter({ hasText: new RegExp(`^${choice}$`) })
      .click();
  }
}

test('TC-WH-13: a warehouse custom field is asked for in the form and shown on the warehouse page', async ({
  page,
}) => {
  const stamp = randomInt(100000, 999999);
  const field = `e2e_wh_${stamp}`;
  const label = `E2E fire certificate ${stamp}`;
  const code = `E2E-${randomInt(100_000, 999_999)}`;
  await signInAs(page, 'orgadmin');
  await link(page, 'Custom fields').click();
  await page.getByRole('button', { name: 'New field' }).click();
  const definition = page.getByRole('dialog');
  // the list is Items, Item types, Suppliers, Warehouses: three steps down from the first, one more to open it
  await definition.getByLabel('Applies to').focus();
  for (let i = 0; i < 4; i++) await page.keyboard.press('ArrowDown'); // the first press opens the list
  await page.keyboard.press('Enter');
  await expect(definition.getByTitle('Warehouses')).toBeVisible();
  await definition.getByLabel('Code').fill(field);
  await definition.getByLabel('Label (English)').fill(label);
  await definition.getByRole('button', { name: 'Save' }).click();
  await expect(definition).toBeHidden();
  await showActiveWarehouseFields(page);
  await expect(page.getByRole('cell', { name: field })).toBeVisible();

  const form = await newWarehouse(page, code, `Case fields ${code}`);
  await form.getByLabel(label).fill('FC-2026-7');
  await form.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByRole('heading', { name: new RegExp(code) })).toBeVisible();
  await expect(page.getByText(label)).toBeVisible();
  await expect(page.getByText('FC-2026-7')).toBeVisible();
  // the History tab lists the creation, with the field's value
  await page.getByRole('tab', { name: 'History' }).click();
  await expect(page.getByText(/created/i).first()).toBeVisible();
  await deactivateCurrent(page);

  // clean up: the field is deactivated (never deleted)
  await link(page, 'Custom fields').click();
  await showActiveWarehouseFields(page);
  await page
    .getByRole('row', { name: new RegExp(field) })
    .getByRole('button', { name: 'Deactivate' })
    .click();
});

test('TC-WH-14: the warehouse screens fit 360 px in every theme and in Bangla', async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await signInAs(page, 'orgadmin');
  await openWarehouse(page, 'WH-A'); // by address: the menu is folded away on a phone
  const url = page.url().split('?')[0];
  const overflow = () =>
    page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
  for (const [theme, language] of [
    ['classic', 'en'],
    ['light', 'en'],
    ['dark', 'en'],
    ['green', 'en'],
    ['green', 'bn'],
  ] as const) {
    await page.evaluate((id) => localStorage.setItem('si-theme', id), theme);
    for (const tab of ['locations', 'team', 'policies', 'audit']) {
      await page.goto(`${url}?tab=${tab}`);
      // the language is a saved preference: it is set with the switch in the top bar
      await page
        .getByRole('button', { name: language === 'bn' ? 'বাং' : 'EN', exact: true })
        .click();
      await expect(page.getByRole('heading', { name: /WH-A/ })).toBeVisible();
      if (language === 'bn') await expect(page.getByRole('tab', { name: 'অবস্থান' })).toBeVisible();
      expect(await overflow(), `${theme} ${language} / ${tab}`).toBeLessThanOrEqual(1);
    }
  }
  await page.getByRole('button', { name: 'EN', exact: true }).click(); // back to English
});

async function pathsOf(browser: Browser, codes: string[]) {
  const context = await browser.newContext();
  const page = await context.newPage();
  await signInAs(page, 'orgadmin');
  const paths: Record<string, string> = {};
  for (const code of codes) {
    await openWarehouse(page, code);
    paths[code] = new URL(page.url()).pathname;
  }
  await context.close();
  return paths;
}

test('TC-SCOPE-05/06: a unit lead sees WH-A and WH-C, a supervisor WH-A and WH-B, and each gets "not found" for the rest', async ({
  browser,
}) => {
  test.setTimeout(120_000);
  const path = await pathsOf(browser, ['WH-A', 'WH-B', 'WH-C']);
  const cases = [
    { user: 'nazrul', sees: ['WH-A', 'WH-C'], hidden: 'WH-B' },
    { user: 'sumi', sees: ['WH-A', 'WH-B'], hidden: 'WH-C' },
  ];
  for (const one of cases) {
    const context = await browser.newContext();
    const page = await context.newPage();
    await signInAs(page, one.user);
    await page.goto('/warehouses');
    for (const code of one.sees)
      await expect(page.getByRole('row', { name: new RegExp(code) })).toBeVisible();
    await expect(page.getByRole('row', { name: new RegExp(one.hidden) })).toHaveCount(0);
    await page.goto(path[one.hidden]!);
    await expect(page.getByText('Warehouse not found')).toBeVisible();
    await page.goto(path['WH-A']!); // the one both reach opens
    await expect(page.getByRole('heading', { name: /WH-A/ })).toBeVisible();
    await context.close();
  }
});
