import { useDisplaySettingsQuery } from '@/api/settings';
import { DEFAULT_DATE_FORMAT, setDateFormat } from '@/components/datetime';
import { setBanglaDigits, setBanglaNumberShapes } from '@/i18n/digits';
import { setFtInUnits } from '@/i18n/lengths';

/**
 * Applies the organization's date format and digit choice to the formatters, before the page renders.
 * Returns a key that changes when they do, so the shell can re-render what is already on screen.
 */
export function useDisplaySettings(): string {
  const { data } = useDisplaySettingsQuery();
  const format = typeof data?.date_format === 'string' ? data.date_format : DEFAULT_DATE_FORMAT;
  const bangla = data?.bangla_digits !== false;
  setDateFormat(format);
  setBanglaDigits(bangla);
  const shapes = data?.bangla_numbers ?? [];
  setBanglaNumberShapes(shapes);
  const feet = data?.ft_in_units ?? [];
  setFtInUnits(feet);
  return `${format}|${bangla}|${shapes.join(' ')}|${feet.join(' ')}`;
}
