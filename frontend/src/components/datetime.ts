import { localizeDigits } from '@/i18n/digits';

export const DEFAULT_DATE_FORMAT = 'DD/MM/YYYY';
let dateFormat = DEFAULT_DATE_FORMAT;

/** Set from the organization's `org.date_format` (see layouts/useDisplaySettings.ts). */
export function setDateFormat(format: string): void {
  dateFormat = format;
}

/** A server timestamp (UTC) as the user reads it: Asia/Dhaka, 24 h, in the organization's date format. */
export function formatDateTime(value: string | null | undefined, language: string): string {
  if (!value) return '—';
  const at = new Date(value);
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat('en-GB', {
      timeZone: 'Asia/Dhaka',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
    })
      .formatToParts(at)
      .map((p) => [p.type, p.value]),
  );
  const monthName = new Intl.DateTimeFormat(language === 'bn' ? 'bn-BD' : 'en-GB', {
    timeZone: 'Asia/Dhaka',
    month: 'short',
  }).format(at);
  const values: Record<string, string> = {
    YYYY: parts.year ?? '',
    MMM: monthName,
    MM: parts.month ?? '',
    DD: parts.day ?? '',
  };
  const date = dateFormat.replace(/YYYY|MMM|MM|DD/g, (token) => values[token] ?? token);
  return localizeDigits(`${date} ${parts.hour}:${parts.minute}`, language);
}
