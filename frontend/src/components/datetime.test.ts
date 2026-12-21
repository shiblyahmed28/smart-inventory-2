import { setBanglaDigits } from '@/i18n/digits';
import { DEFAULT_DATE_FORMAT, formatDateTime, setDateFormat } from './datetime';

const AT = '2026-06-30T18:05:00Z'; // 1 July, 00:05 in Dhaka

afterEach(() => {
  setDateFormat(DEFAULT_DATE_FORMAT);
  setBanglaDigits(true);
});

describe('formatDateTime', () => {
  it.each([
    ['DD/MM/YYYY', '01/07/2026 00:05'],
    ['DD-MM-YYYY', '01-07-2026 00:05'],
    ['YYYY-MM-DD', '2026-07-01 00:05'],
    ['DD MMM YYYY', '01 Jul 2026 00:05'],
  ])('%s, in Asia/Dhaka', (format, expected) => {
    setDateFormat(format);
    expect(formatDateTime(AT, 'en')).toBe(expected);
  });

  it('uses Bangla digits in Bangla unless the organization turned them off', () => {
    expect(formatDateTime(AT, 'bn')).toBe('০১/০৭/২০২৬ ০০:০৫');
    setBanglaDigits(false);
    expect(formatDateTime(AT, 'bn')).toBe('01/07/2026 00:05');
  });

  it('shows a dash for no value', () => {
    expect(formatDateTime(null, 'en')).toBe('—');
  });
});
