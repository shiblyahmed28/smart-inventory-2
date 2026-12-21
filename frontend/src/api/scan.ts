import { apiFetch } from './client';

// What a scanned value names (docs/API.md, sub-phase 7.2).

export interface Resolved {
  target_type: 'ITEM' | 'LOT' | 'UNIT' | 'LOCATION';
  value: string;
  item_id: string | null;
  item_code: string;
  item_name_en: string;
  item_name_bn: string;
  tracking_mode: string;
  lot_id: string | null;
  lot_no: string;
  unit_id: string | null;
  oid: string;
  location_id: string | null;
  location_code: string;
  warehouse_id: string | null;
}

export const resolveScan = (value: string) =>
  apiFetch<Resolved>('/api/v1/scan/resolve/', { method: 'POST', body: { value } });
