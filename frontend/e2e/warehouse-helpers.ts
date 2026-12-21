import { expect } from '@playwright/test';
import type { Page } from '@playwright/test';

/** Search the warehouse list for a code (the list is paged, and earlier runs leave deactivated E2E rows). */
export async function findWarehouse(page: Page, code: string) {
  const box = page.getByRole('searchbox', { name: 'Search code or name' });
  await box.fill(code);
  await box.press('Enter'); // the list searches on Enter
  const row = page.getByRole('row', { name: new RegExp(`${code}(?!\\d)`) }); // not E2E-38940
  await expect(row).toBeVisible();
  return row;
}

/** Open the warehouse list, find a warehouse by its code and open its page. */
export async function openWarehouse(page: Page, code: string) {
  await page.goto('/warehouses');
  const row = await findWarehouse(page, code);
  await row.getByRole('button', { name: 'Open' }).click();
  await expect(page.getByRole('heading', { name: new RegExp(code) })).toBeVisible();
}
