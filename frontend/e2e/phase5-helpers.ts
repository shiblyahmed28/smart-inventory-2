import { execFileSync } from 'node:child_process';
import { resolve } from 'node:path';

// Stock for the Phase 5 manual cases, posted through the posting service inside the running backend (there are no
// document screens until 6.x). Ledger rows cannot be deleted: run against a dev or test database only.
const compose = (args: string[]) =>
  execFileSync('docker', ['compose', '--profile', 'dev', 'exec', '-T', 'backend', ...args], {
    cwd: resolve(process.cwd(), '..'),
    encoding: 'utf8',
  });

/** `make ledger-verify`; throws when a balance, pool or cost layer differs from the movements. */
export const ledgerVerify = () => compose(['python', 'manage.py', 'ledger_verify']);

export interface CaseStock {
  stamp: string;
  bulk: { id: string; sku: string };
  serialized: { id: string; sku: string; oids: string[] };
  numbers: { a: string; b: string; used: string; wrong: string };
}

// bulk: WH-A receives 100 (10 of them then damaged), WH-B 200, and WH-A another receipt of 50 of which 140 of all
// WH-A stock is issued, so that the first receipt cannot be reversed. `wrong` is a receipt of 7 to reverse.
const SCRIPT = `
import json, uuid
from decimal import Decimal
from apps.inventory import selectors
from apps.inventory.models import InventoryUnit
from apps.inventory.services.posting import PostingLine, PostingRequest, post_transaction
from apps.masterdata import services as md
from apps.masterdata.models import Item
from apps.warehouses.models import Location
from core.accounts.models import User
from core.organizations.models import Organization

stamp = uuid.uuid4().hex[:6]
org = Organization.objects.get(code="SPECTRUM-DEMO")
actor = User.objects.get(username="orgadmin")
like = Item.objects.filter(organization=org, is_active=True, tracking_mode="BULK").first()
status = {s.code: s for s in selectors.statuses(org)}
def place(code):
    return Location.objects.filter(organization=org, warehouse__code=code, system_type="", is_active=True,
                                   is_receivable=True).order_by("-full_code").first()
a, b = place("WH-A"), place("WH-B")

def item(kind, tracking):
    return md.create_item(actor, org, {"name_en": f"E2E case {kind} {stamp}", "category": like.category_id,
                                       "item_type": like.item_type_id, "base_uom": like.base_uom_id,
                                       "tracking_mode": tracking})
bulk, serial = item("bulk", "BULK"), item("serial", "SERIALIZED")

def post(txn_type, thing, qty, at, source=None, target=None, **extra):
    line = PostingLine(item_id=thing.pk, qty=Decimal(qty), uom_id=like.base_uom_id,
                       from_location_id=at.pk if source else None, to_location_id=at.pk if target else None,
                       from_status_id=status[source].pk if source else None,
                       to_status_id=status[target].pk if target else None, unit_cost=Decimal("10"))
    request = PostingRequest(organization=org, txn_type=txn_type, lines=(line,) * extra.pop("times", 1),
                             warehouse_id=at.warehouse_id, **extra)
    return post_transaction(request, actor, str(uuid.uuid4())).transaction

first = post("RECEIPT", bulk, 100, a, target="AVAILABLE")
second = post("RECEIPT", bulk, 200, b, target="AVAILABLE")
post("RECEIPT", bulk, 50, a, target="AVAILABLE")
post("ISSUE", bulk, 140, a, source="AVAILABLE",
     counterparty_id=md.party_for(actor, organization=org, actor=actor).pk)
wrong = post("RECEIPT", bulk, 17, a, target="AVAILABLE")
post("STATUS_CHANGE", bulk, 10, a, source="AVAILABLE", target="DAMAGED")
three = post("RECEIPT", serial, 1, a, target="AVAILABLE", times=3)
oids = sorted(InventoryUnit.objects.filter(item=serial).values_list("oid", flat=True))
print("E2E-CASES " + json.dumps({
    "stamp": stamp, "bulk": {"id": str(bulk.pk), "sku": bulk.code},
    "serialized": {"id": str(serial.pk), "sku": serial.code, "oids": oids},
    "numbers": {"a": first.number, "b": second.number, "used": first.number, "wrong": wrong.number},
}))
`;

export function postCaseStock(): CaseStock {
  const out = compose(['python', 'manage.py', 'shell', '-c', SCRIPT]);
  const line = out.split('\n').find((l) => l.startsWith('E2E-CASES '));
  if (!line) throw new Error(`Could not post the case stock: ${out}`);
  return JSON.parse(line.slice('E2E-CASES '.length)) as CaseStock;
}
