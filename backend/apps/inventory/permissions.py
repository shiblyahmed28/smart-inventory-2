"""Permission codes of the inventory app and the identifier code it serves. The other document and ledger codes of
docs/modules/rbac.md are registered by the sub-phases that build their endpoints (5.5, 6.x)."""

from core.rbac.registry import PermissionDef, register

register(
    "inventory",
    PermissionDef("inventory.stock.view", "View stock, lots and units", "মজুত, লট ও ইউনিট দেখা"),
    PermissionDef(
        "inventory.stock.view_value", "View stock values and costs", "মজুতের মূল্য ও দর দেখা", sensitive=True
    ),
    PermissionDef("inventory.opening.post", "Post opening stock", "প্রারম্ভিক মজুত পোস্ট করা", sensitive=True),
    PermissionDef("inventory.stock_in.post", "Receive stock, keep lots and units", "মজুত গ্রহণ, লট ও ইউনিট রাখা"),
    PermissionDef("inventory.stock_out.post", "Issue stock", "মজুত প্রদান"),
    PermissionDef("inventory.mass_stock_in.post", "Receive by scanning on a phone", "ফোনে স্ক্যান করে মজুত গ্রহণ"),
    PermissionDef("inventory.mass_stock_out.post", "Issue by scanning on a phone", "ফোনে স্ক্যান করে মজুত প্রদান"),
    PermissionDef("inventory.return.post", "Take returns and inspect them", "ফেরত গ্রহণ ও পরিদর্শন"),
    PermissionDef("inventory.adjustment.post", "Adjust stock", "মজুত সমন্বয়", sensitive=True),
    PermissionDef("inventory.status.change", "Change stock status", "মজুতের অবস্থা পরিবর্তন"),
    PermissionDef("inventory.pool.move", "Move stock between pools and grades", "পুল ও গ্রেডের মধ্যে মজুত সরানো"),
    PermissionDef("inventory.pool.manage", "Manage stock pools and grades", "মজুত পুল ও গ্রেড ব্যবস্থাপনা"),
    PermissionDef("inventory.transfer.create", "Write transfers", "স্থানান্তর তৈরি"),
    PermissionDef(
        "inventory.transfer.approve", "Approve transfers and settle shortages", "স্থানান্তর অনুমোদন ও ঘাটতি নিষ্পত্তি"
    ),
    PermissionDef("inventory.transfer.dispatch", "Dispatch transfers", "স্থানান্তর পাঠানো"),
    PermissionDef("inventory.transfer.receive", "Receive transfers", "স্থানান্তর গ্রহণ"),
    PermissionDef("inventory.reservation.manage", "Reserve stock by hand", "হাতে মজুত সংরক্ষণ"),
    PermissionDef("inventory.reorder.acknowledge", "Acknowledge reorder warnings", "পুনঃক্রয় সতর্কতা স্বীকার"),
    PermissionDef(
        "inventory.transaction.reverse",
        "Reverse a posted stock transaction",
        "পোস্ট করা মজুত লেনদেন রিভার্স করা",
        sensitive=True,
    ),
)
register(
    "identification",
    PermissionDef("identification.identifier.manage", "Register barcodes and tags", "বারকোড ও ট্যাগ নিবন্ধন"),
)
