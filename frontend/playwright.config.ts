import { defineConfig } from '@playwright/test';

// Runs against the running compose stack (make up). Credentials of a Keycloak test user come from the environment:
//   E2E_BASE_URL (default http://localhost:8080), E2E_USER, E2E_PASSWORD
// Create the user with deploy/scripts/kc-dev-user.sh (dev) or use a seeded user (seed_demo, from 0.5).
export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  fullyParallel: false,
  // Spec files run side by side when E2E_WORKERS > 1 (each file is serial). Default 1 until the parallel run is proven stable.
  workers: Number(process.env.E2E_WORKERS ?? 1),
  reporter: [['list']],
  outputDir: 'test-results',
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://localhost:8080',
    // Use the installed Chrome unless told otherwise (set E2E_CHANNEL= to use Playwright's own Chromium).
    channel:
      process.env.E2E_CHANNEL === undefined ? 'chrome' : process.env.E2E_CHANNEL || undefined,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
});
