import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

/**
 * Demo users come from docs/MANUALS.md ("Demo credentials"), the one place that lists them (demo-only passwords).
 * `E2E_USER` / `E2E_PASSWORD` override them, e.g. for a user made with deploy/scripts/kc-dev-user.sh.
 */
export function demoCredentials(username: string): { user: string; password: string } {
  if (process.env.E2E_USER && process.env.E2E_PASSWORD) {
    return { user: process.env.E2E_USER, password: process.env.E2E_PASSWORD };
  }
  const manuals = readFileSync(resolve(process.cwd(), '../docs/MANUALS.md'), 'utf8');
  for (const line of manuals.split('\n')) {
    const cells = line.split('|').map((c) => c.trim());
    if (cells[2] === username && cells.length > 5)
      return { user: username, password: cells[4] ?? '' };
  }
  throw new Error(`User ${username} is not listed in docs/MANUALS.md`);
}
