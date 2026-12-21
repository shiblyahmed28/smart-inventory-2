import { useTranslation } from 'react-i18next';
import type { Measure } from '@/api/documents';
import { formatQty } from '@/i18n/decimal';
import { localizeDigits } from '@/i18n/digits';

/** How much of one capacity (quantity, weight or volume) the stock in a location uses; theme.html#warehouse. */
export function CapacityMeter({
  label,
  measure,
  unit,
}: {
  label: string;
  measure: Measure;
  unit: string;
}) {
  const { t, i18n } = useTranslation('warehouses');
  const capacity = Number(measure.capacity);
  const known = measure.used !== null && capacity > 0;
  const percent = known ? Math.round((Number(measure.used) / capacity) * 100) : 0;
  const amount = (v: string) => formatQty(v, i18n.language);

  return (
    <div className="capacity">
      <div>
        {label}: {known ? `${amount(measure.used as string)} / ` : ''}
        {amount(measure.capacity)} {unit}
      </div>
      {known ? (
        <div className="capacity-row">
          <div
            className="meter"
            role="meter"
            aria-label={label}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.min(percent, 100)}
          >
            <i
              className={percent >= 80 ? 'hi' : ''}
              style={{ width: `${Math.min(percent, 100)}%` }}
            />
          </div>
          <span>{localizeDigits(`${percent}%`, i18n.language)}</span>
        </div>
      ) : (
        <div className="muted">{t('loc.usedUnknown')}</div>
      )}
    </div>
  );
}
