import { useMutation } from '@tanstack/react-query';
import { apiBlob } from './client';
import { saveBlob } from './imports';
import { useStockQuery } from './inventory';

// Monthly snapshots (docs/API.md, sub-phase 8.6).

export interface Snapshot {
  id: string;
  period_start: string;
  period_end: string;
  taken_at: string;
  closing_value?: string;
}

export interface SnapshotLine {
  warehouse_code: string;
  sku: string;
  item_name_en: string;
  item_name_bn: string;
  unit_code: string;
  opening_qty: string;
  in_qty: string;
  out_qty: string;
  closing_qty: string;
  closing_value?: string;
}

export const useSnapshots = () =>
  useStockQuery<{ results: Snapshot[]; money: boolean }>('snapshots', '/api/v1/snapshots/');

export const useSnapshotLines = (id: string | null, page: number, pageSize: number) =>
  useStockQuery<{ count: number; results: SnapshotLine[] }>(
    'snapshot-lines',
    `/api/v1/snapshots/${id}/lines/`,
    { page, page_size: pageSize },
    Boolean(id),
  );

export function useStatement() {
  return useMutation({
    mutationFn: async (ask: { snapshot: Snapshot; file: 'pdf' | 'xlsx'; language: string }) => {
      const query = new URLSearchParams({
        file: ask.file,
        language: ask.language === 'bn' ? 'bn' : 'en',
      });
      const blob = await apiBlob(
        `/api/v1/snapshots/${ask.snapshot.id}/statement/?${query.toString()}`,
      );
      if (blob)
        saveBlob(blob, `stock-statement-${ask.snapshot.period_start.slice(0, 7)}.${ask.file}`);
    },
  });
}
