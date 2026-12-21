// Fails when the en and bn translation files do not have exactly the same keys (AGENTS.md: CI checks parity).
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

const root = new URL('../src/i18n/', import.meta.url).pathname;
const flatten = (obj, prefix = '') =>
  Object.entries(obj).flatMap(([k, v]) =>
    v && typeof v === 'object' ? flatten(v, `${prefix}${k}.`) : [`${prefix}${k}`],
  );
const load = (lng) =>
  Object.fromEntries(
    readdirSync(join(root, lng))
      .filter((f) => f.endsWith('.json'))
      .map((f) => [f, new Set(flatten(JSON.parse(readFileSync(join(root, lng, f), 'utf8'))))]),
  );

const en = load('en');
const bn = load('bn');
let bad = 0;
for (const file of new Set([...Object.keys(en), ...Object.keys(bn)])) {
  const a = en[file] ?? new Set();
  const b = bn[file] ?? new Set();
  for (const key of a) {
    if (b.has(key)) continue;
    bad++;
    console.error(`missing in bn/${file}: ${key}`);
  }
  for (const key of b) {
    if (a.has(key)) continue;
    bad++;
    console.error(`missing in en/${file}: ${key}`);
  }
}
if (bad) {
  console.error(`i18n parity FAILED: ${bad} difference(s)`);
  process.exit(1);
}
console.log(`i18n parity OK (${Object.keys(en).length} namespaces)`);
