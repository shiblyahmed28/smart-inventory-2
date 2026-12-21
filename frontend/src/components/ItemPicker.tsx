import { localName } from '@/api/masterdata';
import type { Item } from '@/api/masterdata';
import { RemotePicker } from './RemotePicker';
import type { PickerProps } from './RemotePicker';

/** Pick an item by typing part of its SKU, English or Bangla name, or legacy code. */
export function ItemPicker(props: PickerProps) {
  return (
    <RemotePicker<Item>
      {...props}
      resource="items"
      emptyKey="itemPicker"
      label={(item, language) => (
        <span>
          <span className="mono">{item.sku}</span> · {localName(item, language)}
          {item.legacy_code ? <span className="muted"> · {item.legacy_code}</span> : null}
        </span>
      )}
    />
  );
}
