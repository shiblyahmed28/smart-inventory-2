import { localizeDigits } from './digits';
import { formatFtIn, isFtIn } from './lengths';

// The API sends quantities and money as decimal strings. They are formatted as strings: a float would lose digits.

/** Round a decimal string half away from zero to `places` decimals. */
export function roundDecimal(value: string, places: number): string {
  const match = /^(-?)(\d+)(?:\.(\d*))?$/.exec(value.trim());
  if (!match) return value;
  const [, sign = '', int = '0', frac = ''] = match;
  const kept = BigInt(int + frac.slice(0, places).padEnd(places, '0'));
  const scaled = (frac.charAt(places) >= '5' ? kept + 1n : kept)
    .toString()
    .padStart(places + 1, '0');
  const head = scaled.slice(0, scaled.length - places);
  const tail = places ? `.${scaled.slice(-places)}` : '';
  return `${sign && /[1-9]/.test(scaled) ? '-' : ''}${head}${tail}`;
}

/** Bangladeshi grouping (lakh / crore): 1847350.5 -> 18,47,350.5 */
function group(value: string): string {
  const sign = value.startsWith('-') ? '-' : '';
  const [int = '0', frac] = value.replace('-', '').split('.');
  const head =
    int.length > 3
      ? `${int.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ',')},${int.slice(-3)}`
      : int;
  return `${sign}${head}${frac ? `.${frac}` : ''}`;
}

/** A quantity: grouped, without trailing zeros, in the reader's digits. A unit shown as feet-inches gets those. */
export function formatQty(value: string, language: string, uom?: string): string {
  if (isFtIn(uom)) return localizeDigits(formatFtIn(value), language);
  const trimmed = value.includes('.') ? value.replace(/\.?0+$/, '') : value;
  return localizeDigits(group(trimmed), language);
}

/** Money in taka with two decimals: ৳18,47,350.00 */
export function formatMoney(value: string, language: string): string {
  const text = group(roundDecimal(value, 2));
  return localizeDigits(text.startsWith('-') ? `-৳${text.slice(1)}` : `৳${text}`, language);
}

const SCALE = 6;

function toScaled(value: string): bigint | null {
  const match = /^(\d+)(?:\.(\d{0,6}))?$/.exec(value.trim());
  return match ? BigInt((match[1] ?? '0') + (match[2] ?? '').padEnd(SCALE, '0')) : null;
}

/** `qty` x `factor`, both decimal strings, to six decimals; null when either is not a positive decimal. */
export function multiplyDecimals(qty: string, factor: string): string | null {
  const a = toScaled(qty);
  const b = toScaled(factor);
  if (a === null || b === null) return null;
  const product = (a * b).toString().padStart(2 * SCALE + 1, '0');
  return roundDecimal(`${product.slice(0, -2 * SCALE)}.${product.slice(-2 * SCALE)}`, SCALE);
}
