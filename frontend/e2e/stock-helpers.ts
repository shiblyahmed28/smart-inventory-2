import { execFileSync } from 'node:child_process';
import { resolve } from 'node:path';

export interface PostedStock {
  stamp: string;
  bulk: { id: string; sku: string };
  serialized: { id: string; sku: string; oid: string };
  lot: { id: string; lotNo: string; sku: string };
  receipt: string;
  /** The WH-A location the stock was received into. */
  place: string;
}

// There are no stock document screens yet (6.x), so the test posts its own stock the only way there is: the posting
// service, inside the running backend. The ledger is immutable: these rows stay in that database, and
// `seed_demo --reset` cannot remove its masters afterwards. Run it against a dev or test database only.
const SCRIPT = `
import json, uuid
from datetime import date
from decimal import Decimal
from apps.inventory import selectors
from apps.inventory.models import InventoryUnit
from apps.inventory.services import units
from apps.inventory.services.posting import PostingLine, PostingRequest, post_transaction
from apps.masterdata import services as md
from apps.masterdata.models import Item
from apps.warehouses import services as wh
from apps.warehouses.models import Location
from core.accounts.models import User
from core.organizations.models import Organization

stamp = uuid.uuid4().hex[:6]
org = Organization.objects.get(code="SPECTRUM-DEMO")
actor = User.objects.get(username="orgadmin")
like = Item.objects.filter(organization=org, is_active=True, tracking_mode="BULK").first()
place = Location.objects.filter(organization=org, warehouse__code="WH-A", system_type="", is_active=True,
                                is_receivable=True).order_by("-full_code").first()
available = next(s for s in selectors.statuses(org) if s.code == "AVAILABLE")

def item(kind, tracking):
    return md.create_item(actor, org, {"name_en": f"E2E {kind} {stamp}", "name_bn": f"পরীক্ষা {stamp} {kind}",
                                       "category": like.category_id, "item_type": like.item_type_id,
                                       "base_uom": like.base_uom_id, "tracking_mode": tracking})

bulk, serial, lotted = item("bulk", "BULK"), item("serial", "SERIALIZED"), item("lot", "LOT")
lot = units.create_lot(actor, org, {"item": lotted.pk, "lot_no": f"L-{stamp}", "expiry_date": date(2030, 1, 31)})

def receive(thing, qty, **extra):
    line = PostingLine(item_id=thing.pk, qty=Decimal(qty), uom_id=like.base_uom_id, to_location_id=place.pk,
                       to_status_id=available.pk, unit_cost=Decimal("1234.5"), **extra)
    request = PostingRequest(organization=org, txn_type="RECEIPT", lines=(line,), warehouse_id=place.warehouse_id)
    return post_transaction(request, actor, str(uuid.uuid4())).transaction

point = "__REORDER_POINT__"
if point:
    wh.create_item_policy(actor, place.warehouse, {"item": bulk.pk, "reorder_point": point})

receipt = receive(bulk, 1500)
serial_receipt = receive(serial, 1)
receive(lotted, 7, lot_id=lot.pk)
unit = InventoryUnit.objects.get(pk=serial_receipt.lines.get().unit_id)
print("E2E-STOCK " + json.dumps({
    "stamp": stamp, "bulk": {"id": str(bulk.pk), "sku": bulk.code},
    "serialized": {"id": str(serial.pk), "sku": serial.code, "oid": unit.oid},
    "lot": {"id": str(lot.pk), "lotNo": lot.lot_no, "sku": lotted.code}, "receipt": receipt.number, "place": place.full_code,
}))
`;

/** With `reorderPoint`, WH-A wants at least that many of the bulk item, so the receipt of 1500 can raise a warning. */
export function postStock(options: { reorderPoint?: number } = {}): PostedStock {
  const out = execFileSync(
    'docker',
    [
      'compose',
      '--profile',
      'dev',
      'exec',
      '-T',
      'backend',
      'python',
      'manage.py',
      'shell',
      '-c',
      SCRIPT.replace('__REORDER_POINT__', String(options.reorderPoint ?? '')),
    ],
    { cwd: resolve(process.cwd(), '..'), encoding: 'utf8' },
  );
  const line = out.split('\n').find((l) => l.startsWith('E2E-STOCK '));
  if (!line) throw new Error(`Could not post the test stock: ${out}`);
  return JSON.parse(line.slice('E2E-STOCK '.length)) as PostedStock;
}
