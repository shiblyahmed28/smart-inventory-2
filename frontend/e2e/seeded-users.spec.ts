import { expect, test } from '@playwright/test';
import { demoCredentials } from './demo-users';

// Sub-phase 0.5: `make seed` puts the demo users of docs/MANUALS.md into Keycloak; each can sign in.
// (Role-specific screens come with 1.x; here we only prove identity works for different people.)
for (const username of ['orgadmin', 'abul', 'demo2admin']) {
  test(`seeded demo user ${username} can sign in and out`, async ({ page }) => {
    const { user, password } = demoCredentials(username);
    await page.goto('/');
    await page.waitForURL(/\/auth\/realms\/smart-inventory\//);
    await page.locator('#username').fill(user);
    await page.locator('#password').fill(password);
    await page.locator('#kc-login').click();
    await expect(page.getByRole('complementary')).toBeVisible();
    await expect(page.getByTestId('user-menu')).toContainText(new RegExp(user, 'i'));
    await page.getByTestId('user-menu').click();
    // the menu slides open: on a page as long as the dashboard, a click in that moment can miss
    const out = page.getByRole('menuitem', { name: 'Sign out' });
    await expect(out).toBeVisible();
    await expect(page.locator('.ant-dropdown')).not.toHaveClass(/ant-slide-up/);
    await out.click();
    await page.waitForURL(/\/auth\/realms\/smart-inventory\//);
  });
}

test('the password grant is off for every client, including the built-in admin-cli', async ({
  request,
}) => {
  for (const clientId of ['si-web', 'admin-cli']) {
    const { user, password } = demoCredentials('orgadmin');
    const response = await request.post(
      '/auth/realms/smart-inventory/protocol/openid-connect/token',
      {
        form: { grant_type: 'password', client_id: clientId, username: user, password },
      },
    );
    expect(response.status(), clientId).toBe(400);
    expect((await response.json()).error).toBe('unauthorized_client');
  }
});

test('a wrong password is refused', async ({ page }) => {
  await page.goto('/');
  await page.waitForURL(/\/auth\/realms\/smart-inventory\//);
  await page.locator('#username').fill('orgadmin');
  await page.locator('#password').fill('not-the-password');
  await page.locator('#kc-login').click();
  await expect(
    page.locator('#input-error, .pf-v5-c-alert, [role="alert"], .kc-feedback-text').first(),
  ).toBeVisible();
  await expect(page.getByRole('complementary')).toHaveCount(0);
});
