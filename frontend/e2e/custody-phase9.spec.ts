import { expect, test } from '@playwright/test';
import type { Browser, Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { resolve } from 'node:path';
import { demoCredentials } from './demo-users';
import { postStock } from './stock-helpers';

// Sub-phase 9.6: what Rahima was issued shows in the register; Nazrul hands part of it on, asks to write off the
// rest, orgadmin approves, and the clearance drawer follows.

test.use({ actionTimeout: 10_000 });

function backend(script: string): string {
  return execFileSync(
    'docker',
    [
      'compose',
      '--profile',
      'dev',
      'exec',
      '-T',
      'backend',
      'python',
      'manage.py',
      'shell',
      '-c',
      script,
    ],
    { cwd: resolve(process.cwd(), '..'), encoding: 'utf8' },
  );
}

const LEND = `
import uuid
from decimal import Decimal
from apps.inventory.services.posting import PostingLine, PostingRequest, post_transaction
from apps.inventory import selectors
from apps.masterdata import services as md
from apps.masterdata.models import Item
from apps.warehouses.models import Location
from core.accounts.models import Employee, User

actor = User.objects.get(username="orgadmin")
item = Item.objects.get(pk="__ITEM__")
Item.objects.filter(pk=item.pk).update(is_returnable=True)
org = item.organization
place = Location.objects.get(organization=org, warehouse__code="WH-A", full_code="__PLACE__")
available = next(s for s in selectors.statuses(org) if s.code == "AVAILABLE")
borrower = Employee.objects.get(organization=org, user__username="rahima")
party = md.party_for(borrower, organization=org, actor=actor)
line = PostingLine(item_id=item.pk, qty=Decimal(4), uom_id=item.base_uom_id, from_location_id=place.pk,
                   from_status_id=available.pk)
post_transaction(PostingRequest(organization=org, txn_type="ISSUE", lines=(line,), warehouse_id=place.warehouse_id,
                                counterparty_id=party.pk), actor, str(uuid.uuid4()))
`;

async function signedIn(browser: Browser, username: string): Promise<Page> {
  const page = await (await browser.newContext()).newPage();
  const { user, password } = demoCredentials(username);
  await page.goto('/');
  await page.waitForURL(/\/auth\/realms\/smart-inventory\//);
  await page.locator('#username').fill(user);
  await page.locator('#password').fill(password);
  await page.locator('#kc-login').click();
  await expect(page.getByRole('complementary')).toBeVisible();
  await page.getByRole('button', { name: 'EN', exact: true }).click();
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  return page;
}

const overflow = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);

test('custody from issue to hand over, write-off and clearance', async ({ browser }) => {
  test.setTimeout(240_000);
  const stock = postStock();
  backend(LEND.replace('__ITEM__', stock.bulk.id).replace('__PLACE__', stock.place));
  const name = `E2E bulk ${stock.stamp}`;

  const rahima = await signedIn(browser, 'rahima');
  await rahima.getByRole('link', { name: 'My custody' }).click();
  await expect(rahima.getByRole('row', { name: new RegExp(name) })).toContainText('4 ');

  const nazrul = await signedIn(browser, 'nazrul');
  await nazrul.getByRole('link', { name: 'Custody register' }).click();
  await nazrul.getByLabel('Item, OID or issue number').fill(stock.bulk.sku);
  const held = nazrul.getByRole('row', { name: new RegExp(`Rahima.*${name}`) });
  await held.getByRole('button', { name: 'Hand over' }).click();
  const dialog = nazrul.getByRole('dialog');
  await dialog.getByLabel('New holder').fill('EMP-0101');
  await nazrul
    .locator('.ant-select-dropdown:visible .ant-select-item-option', { hasText: 'EMP-0101' })
    .click();
  await dialog.getByLabel(/^Quantity/).fill('1');
  await dialog.getByRole('button', { name: 'Hand over' }).click();
  await expect(nazrul.getByText('Handed over', { exact: true })).toBeVisible();
  await expect(nazrul.getByRole('row', { name: new RegExp(`Rafiqul.*${name}`) })).toBeVisible();

  await held.getByRole('button', { name: 'Write off' }).click();
  await dialog.getByLabel(/^Quantity/).fill('1');
  await dialog.getByLabel('What happened').fill(`Lost ${stock.stamp}`);
  await dialog.getByRole('button', { name: 'Write off' }).click();
  await expect(nazrul.getByText('Sent for approval')).toBeVisible();

  const admin = await signedIn(browser, 'orgadmin');
  await admin.goto('/approvals');
  const waiting = admin.getByRole('row', { name: /CWO.*Custody write-off/ }).last();
  await waiting.getByRole('link').click();
  await expect(admin.getByText(`Lost ${stock.stamp}`, { exact: false })).toBeVisible();
  await admin.goto('/approvals');
  const number = await waiting.getByRole('link').innerText();
  await waiting.getByRole('button', { name: 'Approve' }).click();
  await admin.getByRole('dialog').getByRole('button', { name: 'Approve' }).click();
  await expect(admin.getByRole('link', { name: number })).toHaveCount(0);

  await nazrul.reload();
  await nazrul.getByLabel('Item, OID or issue number').fill(stock.bulk.sku);
  await expect(held).toContainText('2 ');

  await admin.goto('/admin/employees');
  await admin.getByRole('searchbox').fill('EMP-0009');
  await admin.getByRole('searchbox').press('Enter');
  await admin
    .getByRole('row', { name: /EMP-0009/ })
    .getByRole('button', { name: 'Custody' })
    .click();
  await expect(admin.getByRole('dialog').getByText(name)).toBeVisible();
  await expect(admin.getByRole('dialog').getByText(/Not clear/)).toBeVisible();

  // the four themes, then Bangla on a phone
  for (const theme of [0, 1, 2, 3]) {
    await nazrul.locator('.theme-box .swatch').nth(theme).click();
    await nazrul.waitForTimeout(800); // colours fade in
    await nazrul.screenshot({ path: `test-results/custody-theme-${theme}.png`, fullPage: true });
  }
  await nazrul.locator('.theme-box .swatch').nth(0).click();
  await nazrul.getByRole('button', { name: 'বাং', exact: true }).click();
  await nazrul.setViewportSize({ width: 360, height: 740 });
  for (const [path, shot] of [
    ['/custody', 'register'],
    ['/custody/mine', 'mine'],
  ] as const) {
    await nazrul.goto(path);
    await expect(nazrul.getByRole('heading', { level: 1 })).toBeVisible();
    await expect(nazrul.locator('.ant-spin-spinning')).toHaveCount(0);
    expect(await overflow(nazrul), shot).toBeLessThanOrEqual(0);
    await nazrul.screenshot({ path: `test-results/custody-${shot}-360-bn.png`, fullPage: true });
  }
  await nazrul.setViewportSize({ width: 1280, height: 720 });
  await nazrul.getByRole('button', { name: 'EN', exact: true }).click();
});
