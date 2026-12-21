// WCAG contrast. A brand or user colour is accepted only if it reaches 4.5:1 against white (docs/mockup/README.md).
export const MIN_CONTRAST = 4.5;

const HEX = /^#?([0-9a-f]{3}|[0-9a-f]{6})$/i;

export function parseHex(input: string): [number, number, number] | null {
  const m = HEX.exec(input.trim());
  if (!m) return null;
  let h = m[1] as string;
  if (h.length === 3) h = [...h].map((c) => c + c).join('');
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16)) as [number, number, number];
}

function luminance([r, g, b]: [number, number, number]): number {
  const lin = (v: number) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
}

export function contrastRatio(foreground: string, background = '#FFFFFF'): number {
  const f = parseHex(foreground);
  const b = parseHex(background);
  if (!f || !b) return 0;
  const [hi, lo] = [luminance(f), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

export function isAcceptableBrand(color: string, background = '#FFFFFF'): boolean {
  return contrastRatio(color, background) >= MIN_CONTRAST;
}

export function normalizeHex(color: string): string | null {
  const rgb = parseHex(color);
  if (!rgb) return null;
  return `#${rgb
    .map((v) => v.toString(16).padStart(2, '0'))
    .join('')
    .toUpperCase()}`;
}
