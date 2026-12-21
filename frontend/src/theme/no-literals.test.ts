import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';

// AGENTS.md: theme values live only in frontend/src/theme/. Components and stylesheets use CSS variables.
const SRC = join(process.cwd(), 'src');
const HEX = /#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?)\(/;

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? files(path) : [path];
  });
}

describe('theme values', () => {
  it('no hex, rgb() or hsl() colour literal outside src/theme (tests excluded)', () => {
    const offenders = files(SRC)
      .filter(
        (f) =>
          /\.(tsx?|css)$/.test(f) && !f.includes(`${join('src', 'theme')}`) && !/\.test\./.test(f),
      )
      .filter((f) => HEX.test(readFileSync(f, 'utf8')))
      .map((f) => relative(SRC, f));
    expect(offenders).toEqual([]);
  });
});
