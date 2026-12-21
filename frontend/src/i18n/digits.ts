const BN_DIGITS = '০১২৩৪৫৬৭৮৯';

/** Replace ASCII digits with Bangla digits (display only; stored and sent values stay ASCII). */
export function toBanglaDigits(value: string | number): string {
  return String(value).replace(/\d/g, (d) => BN_DIGITS.charAt(Number(d)));
}

let banglaDigits = true;

/** Set from the organization's `org.bangla_digits` (see layouts/useDisplaySettings.ts). */
export function setBanglaDigits(on: boolean): void {
  banglaDigits = on;
}

/** Digits follow the language: Bangla digits in Bangla mode, unless the organization turned them off. */
export function localizeDigits(value: string | number, language: string): string {
  return language === 'bn' && banglaDigits ? toBanglaDigits(value) : String(value);
}

/** Bangladeshi digit grouping, e.g. 1847350 -> "18,47,350" (lakh/crore). */
export function groupBangladeshi(value: number, language = 'en'): string {
  const [int = '0', frac] = Math.abs(value).toString().split('.');
  const head =
    int.length > 3
      ? int.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ',') + ',' + int.slice(-3)
      : int;
  const text = `${value < 0 ? '-' : ''}${head}${frac ? `.${frac}` : ''}`;
  return localizeDigits(text, language);
}

let banglaNumbers: RegExp[] = [];

/** The document numbers the organization shows with Bangla digits, as patterns (from their number series). */
export function setBanglaNumberShapes(shapes: string[]): void {
  banglaNumbers = shapes.map((shape) => new RegExp(shape));
}

/** A document number as its series says to show it. It is stored, sent and typed back with Latin digits. */
export function formatDocNo(number: string): string {
  return banglaNumbers.some((shape) => shape.test(number)) ? toBanglaDigits(number) : number;
}

/** What to search for when a whole number was typed or pasted with Bangla digits. */
export function canonicalSearch(text: string): string {
  const latin = text.replace(/[০-৯]/g, (d) => String(BN_DIGITS.indexOf(d)));
  return banglaNumbers.some((shape) => shape.test(latin)) ? latin : text;
}
