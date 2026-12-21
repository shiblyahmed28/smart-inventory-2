import { expect, test } from '@playwright/test';
import type { Browser, Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { resolve } from 'node:path';
import { demoCredentials } from './demo-users';
import { postStock } from './stock-helpers';

// Sub-phase 9.5: Rahima asks, Sumi approves, Abul issues at the chosen time, Rahima confirms with the code.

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

const SETUP = `
import uuid
from decimal import Decimal
from apps.masterdata.models import Item
from apps.workflow.models import CollectionSlot, EntitlementRule
from apps.workflow.services import entitlements
from core.accounts.models import User
from core.organizations.models import Organization
from core.rbac import selectors as rbac

org = Organization.objects.get(code="SPECTRUM-DEMO")
# slots and rules left by an earlier run would be offered too
CollectionSlot.objects.filter(organization=org, is_active=True).update(is_active=False)
EntitlementRule.objects.filter(organization=org, is_active=True).update(is_active=False)
role = rbac.roles(org).get(code="REQUISITIONER")
entitlements.create_rule(User.objects.get(username="superadmin"), org, {
    "who_type": "ROLE", "role": role.pk, "item": uuid.UUID("__ITEM__"), "qty": Decimal(1),
    "period": "MONTH", "mode": "WARN",
})
`;

const CODE = `
import re, time
from core.notifications.models import Notification

for _ in range(60):
    found = Notification.objects.filter(
        event_type="requisition.handover_code", user__username="rahima", body__contains="__NUMBER__"
    ).first()
    if found:
        print("E2E-CODE " + re.search(r"\\b\\d{6}\\b", found.body).group())
        break
    time.sleep(0.5)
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

const option = (page: Page, text?: string) =>
  page.locator('.ant-select-dropdown:visible .ant-select-item-option', { hasText: text }).first();

/** A time today or tomorrow as a `datetime-local` value, in the browser's own zone. */
const local = (page: Page, hours: number) =>
  page.evaluate((h) => {
    const at = new Date(Date.now() + h * 3_600_000);
    return new Date(at.getTime() - at.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
  }, hours);

test('a requisition from asking to the confirmed handover', async ({ browser }) => {
  test.setTimeout(240_000);
  const stock = postStock();
  backend(SETUP.replace('__ITEM__', stock.bulk.id));

  const rahima = await signedIn(browser, 'rahima');
  await rahima.getByRole('link', { name: 'Requisitions', exact: true }).click();
  await rahima.getByRole('button', { name: 'New requisition' }).click();
  await rahima.getByLabel('Store', { exact: true }).click();
  await option(rahima, 'WH-A').click();
  await rahima.getByLabel('Purpose').fill(`E2E ${stock.stamp}`);
  const item = rahima.getByRole('group', { name: 'Item 1' });
  await item.getByRole('combobox').fill(stock.bulk.sku);
  await option(rahima, stock.bulk.sku).click();
  await item.getByLabel('Quantity').fill('3');
  await rahima.getByRole('button', { name: 'Submit' }).click();
  await expect(rahima.getByRole('heading', { name: /REQ.*Waiting for approval/ })).toBeVisible();
  await expect(rahima.getByText('Over entitlement')).toBeVisible();
  const url = new URL(rahima.url()).pathname;
  const number = (await rahima.getByRole('heading', { level: 1 }).innerText()).split(' · ')[0]!;

  const sumi = await signedIn(browser, 'sumi');
  await sumi.goto(url);
  await sumi.getByLabel(`Approve quantity of ${stock.bulk.sku}`).fill('2');
  await sumi.getByRole('button', { name: 'Save approved quantities' }).click();
  await expect(sumi.getByText('Approved quantities saved')).toBeVisible();
  await sumi.getByRole('button', { name: 'Approve', exact: true }).click();
  await sumi.getByRole('dialog').getByRole('button', { name: 'Approve' }).click();
  await expect(sumi.getByRole('heading', { name: /Approved/ })).toBeVisible();

  const abul = await signedIn(browser, 'abul');
  await abul.getByRole('link', { name: 'Store queue' }).click();
  await abul.getByLabel('From', { exact: true }).fill(await local(abul, 2));
  await abul.getByLabel('To', { exact: true }).fill(await local(abul, 3));
  await abul.getByRole('button', { name: 'Add time' }).click();
  await expect(abul.getByText('Time added')).toBeVisible();

  await rahima.goto(url);
  const collection = rahima.getByRole('region', { name: 'Collection' });
  await collection.getByLabel('Choose a time').click();
  await option(rahima).click();
  await collection.getByRole('button', { name: 'Set time' }).click();
  await expect(collection.getByText(/^Collect:/)).toBeVisible();

  await abul.goto('/requisitions/queue');
  await abul.setViewportSize({ width: 360, height: 740 });
  await expect(abul.getByRole('heading', { level: 1 })).toBeVisible();
  await expect(abul.locator('.ant-spin-spinning')).toHaveCount(0);
  await abul.waitForTimeout(600);
  expect(await overflow(abul), 'queue').toBeLessThanOrEqual(0);
  await abul.screenshot({ path: 'test-results/req-queue-360.png', fullPage: true });
  await abul.setViewportSize({ width: 1280, height: 720 });
  await abul.goto(url);
  await abul.getByRole('button', { name: 'Issue', exact: true }).click();
  await expect(abul.getByRole('heading', { name: `Issue ${number}` })).toBeVisible();
  const scan = abul.getByLabel('Scan an item, unit, lot or place');
  await scan.fill(stock.bulk.sku);
  await scan.press('Enter');
  await expect(abul.getByText('Scanned', { exact: true })).toBeVisible();
  await abul.setViewportSize({ width: 360, height: 740 });
  await abul.waitForTimeout(600); // the side menu slides away
  expect(await overflow(abul)).toBeLessThanOrEqual(0);
  await abul.screenshot({ path: 'test-results/req-issue-360.png', fullPage: true });
  await abul.setViewportSize({ width: 1280, height: 720 });
  await abul.getByRole('button', { name: 'Issue these' }).click();
  await expect(abul.getByRole('heading', { name: /Completed/ })).toBeVisible();
  await abul.getByRole('button', { name: 'Send code to requester' }).click();
  await expect(abul.getByText('Code sent to the requester')).toBeVisible();

  const code = /E2E-CODE (\d{6})/.exec(backend(CODE.replace('__NUMBER__', number)))?.[1];
  expect(code, 'the code reached the requester').toBeTruthy();
  await rahima.goto(url);
  await rahima.getByRole('button', { name: 'Enter handover code' }).click();
  await rahima.getByLabel('Six-digit code').fill(code!);
  await rahima.getByRole('button', { name: 'Confirm receipt' }).click();
  await expect(rahima.getByText('Received (code)')).toBeVisible();

  const note = rahima.waitForEvent('download');
  await rahima.getByRole('button', { name: 'Print note' }).click();
  expect((await note).suggestedFilename()).toBe(`${number}.pdf`);

  // the four themes, then Bangla on a phone
  for (const theme of [0, 1, 2, 3]) {
    await rahima.locator('.theme-box .swatch').nth(theme).click();
    await rahima.screenshot({ path: `test-results/req-theme-${theme}.png`, fullPage: true });
  }
  await rahima.locator('.theme-box .swatch').nth(0).click();
  await rahima.getByRole('button', { name: 'বাং', exact: true }).click();
  await rahima.setViewportSize({ width: 360, height: 740 });
  for (const [path, name] of [
    [url, 'detail'],
    ['/requisitions', 'list'],
    ['/requisitions/new', 'new'],
  ] as const) {
    await rahima.goto(path);
    await expect(rahima.getByRole('heading', { level: 1 })).toBeVisible();
    await expect(rahima.locator('.ant-spin-spinning')).toHaveCount(0);
    expect(await overflow(rahima), name).toBeLessThanOrEqual(0);
    await rahima.screenshot({ path: `test-results/req-${name}-360-bn.png`, fullPage: true });
  }
  await rahima.setViewportSize({ width: 1280, height: 720 });
  await rahima.getByRole('button', { name: 'EN', exact: true }).click();
});
