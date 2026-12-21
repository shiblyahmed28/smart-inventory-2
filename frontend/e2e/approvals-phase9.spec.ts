import { expect, test } from '@playwright/test';
import type { Browser, Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { resolve } from 'node:path';
import { demoCredentials } from './demo-users';
import { postStock } from './stock-helpers';

// Sub-phase 9.2: a chain designed on screen, then an adjustment approved in two steps by two people.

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
import json
import uuid
from decimal import Decimal
from apps.inventory.services.documents import adjustment
from apps.inventory.services.documents.drafts import DocumentLine
from apps.warehouses.models import Location
from apps.workflow.services import design
from core.accounts.models import User
from core.organizations.models import Organization
from core.settings_registry import services as settings

org = Organization.objects.get(code="SPECTRUM-DEMO")
writer = User.objects.get(username="superadmin")
settings.set_value(writer, "inventory.adjustment_approval", True, organization=org)
design.ensure_defaults(org, "adjustment")  # so that switching ours off later leaves the built-in one
place = Location.objects.get(organization=org, warehouse__code="WH-A", full_code="__PLACE__")
line = DocumentLine(item_id=uuid.UUID("__ITEM__"), qty=Decimal(2), location_id=place.pk, direction="OUT")
made = adjustment.create(writer, org, place.warehouse_id, {"reason_code": "COUNT_CORRECTION"}, [line])
print("E2E-DRAFT " + json.dumps({"id": str(made.pk)}))
`;

const TEARDOWN = `
from apps.workflow.models import ApprovalWorkflow
from core.accounts.models import User
from core.organizations.models import Organization
from core.settings_registry import services as settings

org = Organization.objects.get(code="SPECTRUM-DEMO")
settings.set_value(User.objects.get(username="superadmin"), "inventory.adjustment_approval", False, organization=org)
ApprovalWorkflow.objects.filter(organization=org, name_en__startswith="E2E ").update(is_active=False)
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

async function choose(page: Page, label: string, text: string) {
  const dialog = page.getByRole('dialog');
  const box = dialog.getByLabel(label, { exact: true }).last();
  const chosen = dialog.locator('.ant-select-selection-item', { hasText: text });
  // a click on a list that is still moving into place can miss: confirm the choice, and try again if not
  await expect(async () => {
    if ((await chosen.count()) === 0) {
      await box.click();
      await box.fill(text);
      await page
        .locator('.ant-select-dropdown:visible .ant-select-item-option', { hasText: text })
        .first()
        .click();
      await box.press('Escape');
    }
    await expect(chosen).toHaveCount(1, { timeout: 2_000 });
  }).toPass({ timeout: 20_000 });
}

test.afterAll(() => {
  backend(TEARDOWN);
});

test('a two-step adjustment is approved by two different people and then posted', async ({
  browser,
}) => {
  test.setTimeout(120_000);
  const stock = postStock();
  const out = backend(SETUP.replace('__PLACE__', stock.place).replace('__ITEM__', stock.bulk.id));
  const found = out.split('\n').find((l) => l.startsWith('E2E-DRAFT '));
  if (!found) throw new Error(`Could not make the draft: ${out}`);
  const draft = `/adjustments/${(JSON.parse(found.slice(10)) as { id: string }).id}`;
  const chain = `E2E two steps ${stock.stamp}`;

  const first = await signedIn(browser, 'orgadmin');
  await first.goto('/admin/approval-workflows');
  await first.getByRole('button', { name: 'New chain' }).click();
  const dialog = first.getByRole('dialog');
  await dialog.getByLabel('Name (English)').fill(chain);
  await dialog.getByLabel('Priority').fill('1');
  await choose(first, 'People', 'Orgadmin Organization Admin');
  await dialog.getByRole('button', { name: 'Add step' }).click();
  await choose(first, 'People', 'Nazrul');
  await dialog.getByRole('button', { name: 'Save' }).click();
  await expect(first.getByRole('cell', { name: chain, exact: true })).toBeVisible();

  await first.goto(draft);
  const card = first.getByRole('region', { name: 'Approvals' });
  await card.getByRole('button', { name: 'Ask for approval' }).click();
  await expect(card.getByText('Pending approval')).toBeVisible();
  await card.getByRole('button', { name: 'Approve', exact: true }).click();
  await first.getByRole('dialog').getByLabel('Comment (optional)').fill('Counted twice');
  await first.getByRole('dialog').getByRole('button', { name: 'Approve' }).click();
  await expect(card.getByText(/Approved by Orgadmin/)).toBeVisible();
  await expect(card.getByText(/Waiting for: Nazrul/)).toBeVisible();
  await expect(card.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0);

  const second = await signedIn(browser, 'nazrul');
  await second.setViewportSize({ width: 360, height: 800 });
  await second.goto('/approvals');
  await expect(second.getByRole('heading', { name: 'Approvals' })).toBeVisible();
  expect(await overflow(second)).toBeLessThanOrEqual(0);
  await second.goto(draft);
  const theirs = second.getByRole('region', { name: 'Approvals' });
  await expect(theirs.getByText(/Approved by Orgadmin/)).toBeVisible();
  expect(await overflow(second)).toBeLessThanOrEqual(0);
  await theirs.getByRole('button', { name: 'Approve', exact: true }).click();
  await second.getByRole('dialog').getByRole('button', { name: 'Approve' }).click();
  await expect(theirs.getByText(/Approved by Nazrul/)).toBeVisible();

  await first.reload();
  await expect(card.getByText('Approved', { exact: true }).first()).toBeVisible();
  await first.getByRole('button', { name: 'Post', exact: true }).click();
  await expect(first.getByRole('heading', { name: /^ADJ-/ })).toBeVisible();

  // the four themes, then Bangla on a phone, on the two new screens
  await first.goto('/admin/approval-workflows');
  for (const theme of [0, 1, 2, 3]) {
    await first.locator('.theme-box .swatch').nth(theme).click();
    await first.waitForTimeout(800); // colours fade in
    await first.screenshot({ path: `test-results/approvals-theme-${theme}.png`, fullPage: true });
  }
  await first.locator('.theme-box .swatch').nth(0).click();
  await first.getByRole('button', { name: 'বাং' }).click();
  await expect(first.getByRole('heading', { name: 'অনুমোদনের ধাপক্রম' })).toBeVisible();
  await first.setViewportSize({ width: 360, height: 800 });
  await expect(first.getByRole('cell', { name: chain, exact: true })).toBeVisible();
  expect(await overflow(first)).toBeLessThanOrEqual(0);
  await first.goto('/approvals');
  await expect(first.getByRole('heading', { name: 'অনুমোদন' })).toBeVisible();
  expect(await overflow(first)).toBeLessThanOrEqual(0);
  await first.setViewportSize({ width: 1280, height: 800 });
  await first.getByRole('button', { name: 'EN', exact: true }).click();
});
