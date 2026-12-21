import { execFileSync } from 'node:child_process';
import { resolve } from 'node:path';
import { expect, test } from '@playwright/test';
import { demoCredentials } from './demo-users';

// TC-SCOPE-03 (docs/MANUALS.md): Sumi finds 300 blue ball pens in WH-A and WH-B, and nothing of WH-C.

const SCRIPT = `
import uuid
from decimal import Decimal
from apps.inventory import selectors
from apps.inventory.services.posting import PostingLine, PostingRequest, post_transaction
from apps.masterdata import services as md
from apps.masterdata.models import Item
from apps.warehouses.models import Location
from core.accounts.models import User
from core.organizations.models import Organization

org = Organization.objects.get(code="SPECTRUM-DEMO")
actor = User.objects.get(username="orgadmin")
like = Item.objects.filter(organization=org, is_active=True, tracking_mode="BULK").first()
name = "Ball pen, blue " + uuid.uuid4().hex[:6]
pen = md.create_item(actor, org, {"name_en": name, "category": like.category_id, "item_type": like.item_type_id,
                                  "base_uom": like.base_uom_id, "tracking_mode": "BULK"})
available = next(s for s in selectors.statuses(org) if s.code == "AVAILABLE")
for code, qty in (("WH-A", 100), ("WH-B", 200), ("WH-C", 50)):
    place = Location.objects.get(organization=org, warehouse__code=code, system_type="RECEIVING")
    line = PostingLine(item_id=pen.pk, qty=Decimal(qty), uom_id=pen.base_uom_id, to_location_id=place.pk,
                       to_status_id=available.pk, unit_cost=Decimal("5"))
    request = PostingRequest(organization=org, txn_type="RECEIPT", lines=(line,), warehouse_id=place.warehouse_id)
    post_transaction(request, actor, str(uuid.uuid4()))
print("E2E-PEN " + name)
`;

function postPens(): string {
  const out = execFileSync(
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
      SCRIPT,
    ],
    { cwd: resolve(process.cwd(), '..'), encoding: 'utf8' },
  );
  const line = out.split('\n').find((l) => l.startsWith('E2E-PEN '));
  if (!line) throw new Error(`Could not post the pens: ${out}`);
  return line.slice('E2E-PEN '.length);
}

test('TC-SCOPE-03: a supervisor of WH-A and WH-B finds 300 pens and nothing of WH-C', async ({
  page,
}) => {
  const name = postPens();
  const { user, password } = demoCredentials('sumi');
  await page.goto('/');
  await page.waitForURL(/\/auth\/realms\/smart-inventory\//);
  await page.locator('#username').fill(user);
  await page.locator('#password').fill(password);
  await page.locator('#kc-login').click();
  await expect(page.getByRole('complementary')).toBeVisible();
  await page.getByRole('button', { name: 'EN', exact: true }).click();
  await page.getByRole('complementary').getByRole('link', { name: 'Stock enquiry' }).click();
  await page.getByPlaceholder('Search item, SKU or name').fill(name);
  await page.getByPlaceholder('Search item, SKU or name').press('Enter');
  const rows = page.getByRole('row').filter({ hasText: name });
  await expect(rows).toHaveCount(2);
  await expect(page.getByRole('row').filter({ hasText: 'WH-C' })).toHaveCount(0);
  await expect(page.getByRole('row').filter({ hasText: /300/ })).toHaveCount(1);
  await page.screenshot({ path: 'test-results/scope-03.png', fullPage: true });
});
