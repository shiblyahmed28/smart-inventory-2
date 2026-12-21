import { useCan } from '@/auth/useCan';
import { useAllRows } from './masterdata';
import type { Master } from './masterdata';

// Stock pools and grades (CR-101). Screens show them only where there is a choice to make.

export interface Dimension extends Master {
  sort: number;
  is_default: boolean;
  color?: string;
  value_factor?: string;
}

const active = (rows: Dimension[]) => rows.filter((r) => r.is_active);

export function useDimensions() {
  const can = useCan();
  const may = can('inventory.stock.view');
  const pools =
    useAllRows<Dimension>('stock-pools', '/api/v1/stock-pools/', {}, may).data?.results ?? [];
  const grades =
    useAllRows<Dimension>('stock-grades', '/api/v1/stock-grades/', {}, may).data?.results ?? [];
  return {
    pools: active(pools),
    grades: active(grades),
    showPool: active(pools).length > 1,
    showGrade: active(grades).length > 1,
    defaultPool: pools.find((r) => r.is_default)?.id ?? '',
    defaultGrade: grades.find((r) => r.is_default)?.id ?? '',
  };
}
