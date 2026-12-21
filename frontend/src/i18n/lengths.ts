// Feet and inches for units shown as `ft-in` (CR-103). The stored and sent quantity is always decimal feet.
// Mirrors backend core/common/lengths.py. Whole-number arithmetic: a float would lose digits.

const BN_DIGITS = '০১২৩৪৫৬৭৮৯';
const MICRO = 1_000_000n;

let units = new Set<string>();

/** The unit codes the organization writes as feet and inches (from /display-settings/). */
export function setFtInUnits(codes: string[]): void {
  units = new Set(codes);
}

export function isFtIn(uomCode: string | null | undefined): boolean {
  return !!uomCode && units.has(uomCode);
}

/** A decimal string as millionths; extra places are rounded half up. */
function micro(value: string): bigint {
  const [int = '0', frac = ''] = value.split('.');
  const kept = BigInt(int) * MICRO + BigInt(frac.slice(0, 6).padEnd(6, '0'));
  return frac.charAt(6) >= '5' ? kept + 1n : kept;
}

/** millionths as a decimal string without trailing zeros */
function decimal(value: bigint, places: number): string {
  const scale = 10n ** BigInt(places);
  const rest = (value % scale).toString().padStart(places, '0').replace(/0+$/, '');
  return `${value / scale}${rest ? `.${rest}` : ''}`;
}

const NUM = String.raw`\d+(?:\.\d+)?`;
const FEET_INCHES = new RegExp(String.raw`^(-)?(\d+)\s*(?:['′]\s*-?|-)\s*(${NUM})\s*(?:"|″)?$`);
const FEET = new RegExp(String.raw`^(-)?(${NUM})\s*['′]?$`);
const INCHES = new RegExp(String.raw`^(-)?(${NUM})\s*(?:"|″)$`);

/** `712'-6"`, `712-6`, `712.5`, `712'` or `6"` as a decimal string of feet; null when it is not a length. */
export function parseFtIn(text: string): string | null {
  const given = text.trim().replace(/[০-৯]/g, (d) => String(BN_DIGITS.indexOf(d)));
  let sign: string | undefined;
  let feet = '0';
  let inches = '0';
  let found = FEET_INCHES.exec(given);
  if (found) {
    [, sign, feet = '0', inches = '0'] = found;
  } else if ((found = FEET.exec(given))) {
    [, sign, feet = '0'] = found;
  } else if ((found = INCHES.exec(given))) {
    [, sign, inches = '0'] = found;
  } else return null;
  const twelfths = micro(inches);
  if (FEET_INCHES.test(given) && twelfths >= 12n * MICRO) return null;
  const total = micro(feet) + (twelfths + 6n) / 12n;
  return `${sign && total ? '-' : ''}${decimal(total, 6)}`;
}

/** 712.5 -> `712′-6″`, inches to three places. */
export function formatFtIn(value: string): string {
  const negative = value.startsWith('-');
  const size = micro(value.replace('-', ''));
  let feet = size / MICRO;
  let thousandths = ((size % MICRO) * 12n + 500n) / 1000n;
  if (thousandths >= 12_000n) {
    feet += 1n;
    thousandths -= 12_000n;
  }
  const sign = negative && (feet || thousandths) ? '-' : '';
  return `${sign}${feet}′-${decimal(thousandths, 3)}″`;
}
