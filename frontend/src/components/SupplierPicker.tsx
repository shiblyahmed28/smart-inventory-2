import { localName } from '@/api/masterdata';
import type { Supplier } from '@/api/masterdata';
import { RemotePicker } from './RemotePicker';
import type { PickerProps } from './RemotePicker';

/** Pick an active supplier by code, name, contact or phone. Needs `masterdata.supplier.view`. */
export function SupplierPicker(props: PickerProps) {
  return (
    <RemotePicker<Supplier>
      {...props}
      resource="suppliers"
      emptyKey="supplierPicker"
      label={(supplier, language) => (
        <span>
          <span className="mono">{supplier.code}</span> · {localName(supplier, language)}
        </span>
      )}
    />
  );
}
