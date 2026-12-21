import { expect, test } from '@playwright/test';
import type { Browser, Page } from '@playwright/test';
import { demoCredentials } from './demo-users';

// Sub-phase 8.7: the demo script of docs/MANUALS.md, step by step, on a stack freshly seeded with
// `seed_demo --profile demo`. Skipped elsewhere: it needs those exact quantities and posts stock of its own.
//   DEMO_STORY=1 E2E_BASE_URL=http://localhost:8088 MAILPIT_URL=http://localhost:8025 pnpm exec playwright test demo-v1

test.skip(!process.env.DEMO_STORY, 'needs a freshly seeded demo stack (DEMO_STORY=1)');
test.describe.configure({ mode: 'serial' });
test.use({ actionTimeout: 15_000 });

const PAPER = 'PAP-00001'; // A4 Paper 70 gsm
const PEN = 'STA-00001'; // Ball Pen Blue
const LAPTOP = 'COM-00001';
const UNOPENED = 'CAB-00001'; // has no stock anywhere yet

async function signIn(browser: Browser, username: string): Promise<Page> {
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

const option = (page: Page, text: string | RegExp) =>
  page.locator('.ant-select-dropdown:visible .ant-select-item-option', { hasText: text }).first();

async function pick(page: Page, label: string, text: string) {
  await page.getByLabel(label, { exact: true }).click();
  await option(page, text).click();
}

/** A wedge scanner: the whole code in a few milliseconds, then Enter. */
async function scan(page: Page, value: string) {
  const box = page.getByRole('textbox', { name: /^Scan/ });
  await box.focus();
  await page.keyboard.type(value, { delay: 2 });
  await page.keyboard.press('Enter');
}

test('1-3: the admin signs in; setup, warehouses, roles and assignments are there', async ({
  browser,
}) => {
  const page = await signIn(browser, 'orgadmin');
  await expect(page.getByRole('banner')).toContainText('Spectrum Demo Ltd.');
  await page.goto('/admin/setup');
  await expect(page.getByTestId('setup-openingStock')).toContainText('Done');
  await page.goto('/warehouses');
  for (const code of ['WH-A', 'WH-B', 'WH-C'])
    await expect(page.getByRole('row').filter({ hasText: code })).toBeVisible();
  await page.goto('/admin/roles');
  await expect(page.getByText('Store Keeper').first()).toBeVisible();
  await expect(page.getByText('Supervisor').first()).toBeVisible();
});

test('4: opening stock from a file, one bad row first', async ({ browser }) => {
  const page = await signIn(browser, 'orgadmin');
  await page.goto('/opening-stock');
  await page.getByRole('link', { name: 'Import from Excel' }).click();
  const upload = async (row: string) => {
    await page.locator('input[type=file]').setInputFiles({
      name: 'opening.csv',
      mimeType: 'text/csv',
      buffer: Buffer.from(`warehouse,location,sku,qty,unit_cost,lot_no\n${row}\n`, 'utf8'),
    });
    await page.getByRole('button', { name: 'Upload and check' }).click();
  };
  await upload(`WH-A,NOWHERE,${UNOPENED},40,120,`);
  await expect(page.getByRole('button', { name: 'Import now' })).toBeDisabled();
  await page.getByRole('button', { name: 'Start another import' }).click();
  await upload(`WH-A,A-01-R1-S1,${UNOPENED},40,120,`);
  await page.getByRole('button', { name: 'Import now' }).click();
  await expect(page.getByText('The import is finished.')).toBeVisible({ timeout: 30_000 });
});

test('5: paper is received by scanning; twenty laptops get serials and labels', async ({
  browser,
}) => {
  test.setTimeout(180_000);
  const page = await signIn(browser, 'moinal');
  await page.goto('/stock-in/new');
  await pick(page, 'Warehouse', 'Central Store');
  await scan(page, PAPER);
  await expect(page.getByText(`Added ${PAPER}`)).toBeVisible();
  await scan(page, PAPER);
  await expect(page.getByRole('textbox', { name: 'Quantity' })).toHaveValue('2');
  await page.getByRole('button', { name: 'Post', exact: true }).click();
  await expect(page.getByRole('heading', { name: /RCV-/ })).toBeVisible();

  await page.goto('/scan/in');
  await pick(page, 'Warehouse', 'Central Store');
  await page.getByRole('button', { name: 'Start scanning' }).click();
  await page.getByRole('button', { name: 'Add by hand' }).click();
  await page.getByLabel('Item', { exact: true }).fill(LAPTOP);
  await option(page, LAPTOP).click();
  await page.getByLabel('Location', { exact: true }).click();
  await page.locator('.ant-select-tree-title', { hasText: 'A-01-R1-S1' }).click();
  await page.getByLabel('Unit cost').fill('65000');
  const serial = (n: number) => `DEMO-LT-${String(n).padStart(3, '0')}`;
  await page.getByLabel('Serial number').fill(serial(1));
  await page.getByRole('button', { name: 'Add rows' }).click();
  await expect(page.getByTestId('counter-scanned')).toContainText('1');
  for (let n = 2; n <= 20; n += 1) await scan(page, serial(n));
  await expect(page.getByTestId('counter-valid')).toContainText('20');
  await page.getByRole('button', { name: 'Post (20)' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Post (20)' }).click();
  await page.getByRole('link', { name: 'Open the document' }).click();
  await page.getByRole('button', { name: /Print labels/ }).click();
  const download = page.waitForEvent('download');
  await page.getByRole('dialog').getByRole('button', { name: 'Download' }).click();
  expect((await download).suggestedFilename()).toMatch(/\.pdf$/);
});

let transfer = '';

test('8: fifty reams go to WH-B, forty-five arrive, five are written off', async ({ browser }) => {
  const abul = await signIn(browser, 'abul');
  await abul.goto('/transfers');
  await abul.getByRole('button', { name: 'New transfer' }).click();
  await pick(abul, 'From warehouse', 'Central Store');
  await pick(abul, 'To warehouse', 'WH-B');
  await abul.getByLabel('Item', { exact: true }).fill(PAPER);
  await option(abul, PAPER).click();
  await abul.getByLabel('Location', { exact: true }).fill('A-01-R1-S1');
  await abul.locator('.ant-select-tree-title', { hasText: 'A-01-R1-S1' }).click();
  await abul.getByRole('textbox', { name: 'Quantity' }).fill('50');
  await abul.getByRole('button', { name: 'Dispatch' }).click();
  await expect(abul.getByRole('heading', { name: /^TRF-/ })).toBeVisible();
  transfer = new URL(abul.url()).pathname;

  const hossain = await signIn(browser, 'hossain');
  await hossain.goto(transfer);
  await hossain.getByRole('button', { name: 'Receive' }).click();
  const receipt = hossain.getByRole('dialog');
  await receipt.getByLabel('Quantity arrived').fill('45');
  await receipt.getByRole('button', { name: 'Record receipt' }).click();
  await expect(hossain.getByText('Partly received', { exact: true })).toBeVisible();

  const admin = await signIn(browser, 'orgadmin');
  await admin.goto(transfer);
  await admin.getByRole('button', { name: 'Settle shortage' }).click();
  const settle = admin.getByRole('dialog');
  await expect(settle).toContainText(': 5');
  await settle.getByRole('button', { name: 'Settle' }).click();
  await expect(admin.getByText('Written off').first()).toBeVisible();
});

test('9: the supervisor sees 100 + 200 pens and nothing of WH-C', async ({ browser }) => {
  const page = await signIn(browser, 'sumi');
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible();
  await page.getByRole('complementary').getByRole('link', { name: 'Stock enquiry' }).click();
  const box = page.getByPlaceholder('Search item, SKU or name');
  await box.fill(PEN);
  await box.press('Enter');
  const rows = page.getByRole('row').filter({ hasText: PEN });
  await expect(rows).toHaveCount(2);
  await expect(rows.filter({ hasText: 'WH-A' })).toContainText('100');
  await expect(rows.filter({ hasText: 'WH-B' })).toContainText('200');
  await expect(page.getByRole('row').filter({ hasText: '300' })).toHaveCount(1);
  await expect(page.getByRole('row').filter({ hasText: 'WH-C' })).toHaveCount(0);
});

// Steps 6 and 7 (v1.4) run after step 9, so the pen totals there are still the story's.
let requisition = '';
let requisitionNo = '';

/** A time today as a `datetime-local` value, in the browser's own zone. */
const local = (page: Page, hours: number) =>
  page.evaluate((h) => {
    const at = new Date(Date.now() + h * 3_600_000);
    return new Date(at.getTime() - at.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
  }, hours);

test('6: rahima asks for paper and pens; the pens need a second approval', async ({ browser }) => {
  test.setTimeout(120_000);
  const rahima = await signIn(browser, 'rahima');
  await rahima.getByRole('link', { name: 'Requisitions', exact: true }).click();
  await rahima.getByRole('button', { name: 'New requisition' }).click();
  await pick(rahima, 'Store', 'WH-A');
  await rahima.getByLabel('Purpose').fill('Month-end stationery');
  const line = async (n: number, sku: string, qty: string) => {
    const item = rahima.getByRole('group', { name: `Item ${n}` });
    await item.getByRole('combobox').fill(sku);
    await option(rahima, sku).click();
    await item.getByLabel('Quantity').fill(qty);
  };
  await line(1, PAPER, '5');
  await rahima.getByRole('button', { name: 'Add item' }).click();
  await line(2, PEN, '10');
  await rahima.getByRole('button', { name: 'Submit' }).click();
  await expect(rahima.getByRole('heading', { name: /REQ.*Waiting for approval/ })).toBeVisible();
  requisition = new URL(rahima.url()).pathname;
  requisitionNo = (await rahima.getByRole('heading', { level: 1 }).innerText()).split(' · ')[0]!;

  for (const username of ['sumi', 'nazrul']) {
    const page = await signIn(browser, username);
    await page.goto(requisition);
    await page.getByRole('button', { name: 'Approve', exact: true }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Approve' }).click();
    await expect(page.getByRole('dialog')).toHaveCount(0);
  }
  await rahima.goto(requisition);
  await expect(rahima.getByRole('heading', { name: /Approved/ })).toBeVisible();
});

test('7: abul issues at the chosen time; rahima confirms with the code', async ({
  browser,
  request,
}) => {
  test.setTimeout(180_000);
  const abul = await signIn(browser, 'abul');
  await abul.getByRole('link', { name: 'Store queue' }).click();
  await abul.getByLabel('From', { exact: true }).fill(await local(abul, 2));
  await abul.getByLabel('To', { exact: true }).fill(await local(abul, 3));
  await abul.getByRole('button', { name: 'Add time' }).click();
  await expect(abul.getByText('Time added')).toBeVisible();

  const rahima = await signIn(browser, 'rahima');
  await rahima.goto(requisition);
  const collection = rahima.getByRole('region', { name: 'Collection' });
  await collection.getByLabel('Choose a time').click();
  await rahima.locator('.ant-select-dropdown:visible .ant-select-item-option').first().click();
  await collection.getByRole('button', { name: 'Set time' }).click();
  await expect(collection.getByText(/^Collect:/)).toBeVisible();

  await abul.goto(requisition);
  await abul.getByRole('button', { name: 'Issue', exact: true }).click();
  await abul.getByRole('button', { name: 'Issue these' }).click();
  await expect(abul.getByRole('heading', { name: /Completed/ })).toBeVisible();
  await abul.getByRole('button', { name: 'Send code to requester' }).click();
  await expect(abul.getByText('Code sent to the requester')).toBeVisible();

  const mailpit = process.env.MAILPIT_URL ?? 'http://localhost:8025';
  let code = '';
  await expect
    .poll(
      async () => {
        const found = await request.get(`${mailpit}/api/v1/search?query=${requisitionNo}`);
        const { messages } = (await found.json()) as { messages: { ID: string }[] };
        for (const { ID } of messages) {
          const mail = await request.get(`${mailpit}/api/v1/message/${ID}`);
          const text = ((await mail.json()) as { Text: string }).Text;
          // the number of the requisition has six digits too
          code = /(?<![\d-])\d{6}(?!\d)/.exec(text.replaceAll(requisitionNo, ''))?.[0] ?? code;
        }
        return code;
      },
      { timeout: 60_000 },
    )
    .not.toBe('');
  await rahima.goto(requisition);
  await rahima.getByRole('button', { name: 'Enter handover code' }).click();
  await rahima.getByLabel('Six-digit code').fill(code);
  await rahima.getByRole('button', { name: 'Confirm receipt' }).click();
  await expect(rahima.getByText('Received (code)')).toBeVisible();
});

test('10: the low-stock and month-end e-mails have arrived', async ({ request }) => {
  const mailpit = process.env.MAILPIT_URL ?? 'http://localhost:8025';
  const inbox = async () => {
    const answer = await request.get(`${mailpit}/api/v1/messages?limit=200`);
    return ((await answer.json()) as { messages: { Subject: string; Attachments: number }[] })
      .messages;
  };
  // the statement of a whole month takes the worker a minute
  await expect
    .poll(async () => (await inbox()).filter((m) => m.Attachments === 2).length, {
      timeout: 120_000,
    })
    .toBeGreaterThan(0);
  expect((await inbox()).some((m) => /low|reorder/i.test(m.Subject))).toBe(true);
});

test('11: a keeper of WH-A cannot open a WH-B document', async ({ browser }) => {
  const hossain = await signIn(browser, 'hossain');
  await hossain.goto('/stock-in');
  const first = hossain.getByRole('row').filter({ hasText: /RCV-/ }).first();
  await first.getByRole('link').or(first.getByRole('button')).first().click();
  await expect(hossain.getByRole('heading', { name: /RCV-/ })).toBeVisible();
  const path = new URL(hossain.url()).pathname;

  const abul = await signIn(browser, 'abul');
  await abul.goto(path);
  await expect(abul.getByText(/not found/i).first()).toBeVisible();
  await expect(abul.getByRole('heading', { name: /RCV-/ })).toHaveCount(0);
});

test('12: Bangla and the four themes, on a phone too', async ({ browser }) => {
  const page = await signIn(browser, 'orgadmin');
  const faults: string[] = [];
  page.on('console', (m) => {
    if (/Content Security Policy/i.test(m.text())) faults.push(m.text());
  });
  for (const theme of ['classic', 'light', 'dark', 'green']) {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.locator(`[data-theme-id="${theme}"]`).click();
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
    await page.screenshot({ path: `test-results/demo-${theme}.png` });
  }
  await page.locator('[data-theme-id="classic"]').click();
  await page.getByRole('button', { name: 'বাং', exact: true }).click();
  await page.setViewportSize({ width: 360, height: 740 });
  for (const path of ['/', '/stock', '/transfers', '/reports/snapshots']) {
    await page.goto(path);
    await expect(page.locator('h1')).toBeVisible();
    await expect
      .poll(() => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth))
      .toBeLessThanOrEqual(0);
  }
  await page.screenshot({ path: 'test-results/demo-360-bn.png' });
  await page.getByRole('button', { name: 'EN', exact: true }).click();
  expect(faults).toEqual([]);
});
