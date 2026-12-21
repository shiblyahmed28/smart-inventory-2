"""Demo master data: units with conversions, a category tree, item types (3.1), about 200 items with Bangla names and
three custom fields (3.2), for both demo organizations. Idempotent: rows are found by (organization, code) or, for
items, by English name, and left alone when they exist."""

# ruff: noqa: E501

from __future__ import annotations

from decimal import Decimal

from django.db import transaction

from core.accounts.models import Employee
from core.common.seeding import SeedContext, SeedResult, seeder
from core.organizations.models import Organization, OrgUnit

from . import services
from .models import (
    UOM,
    Category,
    CustomFieldDefinition,
    CustomFieldValue,
    Item,
    ItemType,
    Party,
    SkuCounter,
    Supplier,
    UomClass,
    UOMConversion,
)

# code, name_en, name_bn, symbol, class, decimals allowed
UNITS = (
    ("PCS", "Piece", "পিস", "pcs", UomClass.COUNT, False),
    ("BOX", "Box", "বক্স", "box", UomClass.COUNT, False),
    ("SET", "Set", "সেট", "set", UomClass.COUNT, False),
    ("PAIR", "Pair", "জোড়া", "pair", UomClass.COUNT, False),
    ("REAM", "Ream", "রিম", "ream", UomClass.COUNT, False),
    ("DOZEN", "Dozen", "ডজন", "doz", UomClass.COUNT, False),
    ("ROLL", "Roll", "রোল", "roll", UomClass.COUNT, False),
    ("KG", "Kilogram", "কিলোগ্রাম", "kg", UomClass.WEIGHT, True),
    ("G", "Gram", "গ্রাম", "g", UomClass.WEIGHT, True),
    ("L", "Litre", "লিটার", "L", UomClass.VOLUME, True),
    ("ML", "Millilitre", "মিলিলিটার", "mL", UomClass.VOLUME, True),
    ("M", "Metre", "মিটার", "m", UomClass.LENGTH, True),
    ("CM", "Centimetre", "সেন্টিমিটার", "cm", UomClass.LENGTH, True),
)
# 1 from = factor to (a box of 12 is the packing the demo uses)
CONVERSIONS = (
    ("BOX", "PCS", "12"), ("DOZEN", "PCS", "12"), ("PAIR", "PCS", "2"),
    ("KG", "G", "1000"), ("L", "ML", "1000"), ("M", "CM", "100"),
)  # fmt: skip
# code, name_en, name_bn, parent code, SKU prefix
CATEGORIES = (
    ("STATIONERY", "Stationery", "স্টেশনারি", None, "STA"),
    ("PAPER", "Paper", "কাগজ", "STATIONERY", "PAP"),
    ("ICT", "ICT Equipment", "আইসিটি সরঞ্জাম", None, "ICT"),
    ("COMPUTERS", "Computers", "কম্পিউটার", "ICT", "COM"),
    ("NETWORK", "Networking", "নেটওয়ার্কিং", "ICT", "NET"),
    ("PRINTING", "Printing supplies", "প্রিন্টিং সামগ্রী", "ICT", "PRN"),
    ("ELECTRICAL", "Electrical", "বৈদ্যুতিক", None, "ELE"),
    ("CABLES", "Cables", "ক্যাবল", "ELECTRICAL", "CAB"),
)
# code, name_en, name_bn, tracking, returnable
ITEM_TYPES = (
    ("CONSUMABLE", "Consumable", "ভোগ্যপণ্য", "BULK", False),
    ("ASSET", "Asset", "সম্পদ", "SERIALIZED", True),
    ("SPARE", "Spare part", "খুচরা যন্ত্রাংশ", "LOT", False),
)


# category code, item type code, base unit, purchase unit (or None), English name, Bangla name, variants "en|bn"
# The eight items of the mockup are among them: A4 Paper, Ball Pen, Toner Cartridge, Laptop, ONU Router, Copper Cable,
# Register Book and Stapler.
LINES = (
    ("PAPER", "CONSUMABLE", "REAM", None, "A4 Paper", "এ-ফোর কাগজ", ("70 gsm|70 জিএসএম", "80 gsm|80 জিএসএম", "100 gsm|100 জিএসএম")),
    ("PAPER", "CONSUMABLE", "REAM", None, "A3 Paper", "এ-থ্রি কাগজ", ("70 gsm|70 জিএসএম", "80 gsm|80 জিএসএম")),
    ("PAPER", "CONSUMABLE", "REAM", None, "Legal Paper", "লিগ্যাল কাগজ", ("70 gsm|70 জিএসএম", "80 gsm|80 জিএসএম")),
    ("PAPER", "CONSUMABLE", "PCS", "BOX", "Photo Paper", "ফটো পেপার", ("Glossy|চকচকে", "Matte|ম্যাট")),
    ("PAPER", "CONSUMABLE", "PCS", None, "Sticky Notes", "স্টিকি নোট", ("Yellow|হলুদ", "Pink|গোলাপি", "Blue|নীল", "Green|সবুজ")),
    ("PAPER", "CONSUMABLE", "PCS", "BOX", "Envelope", "খাম", ("A4 white|এ-ফোর সাদা", "A4 brown|এ-ফোর বাদামি", "DL white|ডিএল সাদা", "A5 white|এ-ফাইভ সাদা")),
    ("PAPER", "CONSUMABLE", "PCS", None, "File Folder", "ফাইল ফোল্ডার", ("Blue|নীল", "Red|লাল", "Green|সবুজ", "Yellow|হলুদ", "Black|কালো")),
    ("PAPER", "CONSUMABLE", "PCS", None, "Register Book", "রেজিস্টার খাতা", ("100 pages|100 পাতা", "200 pages|200 পাতা", "300 pages|300 পাতা", "400 pages|400 পাতা")),
    ("PAPER", "CONSUMABLE", "PCS", "DOZEN", "Notebook", "নোটবুক", ("A5 ruled|এ-ফাইভ রুলড", "A4 ruled|এ-ফোর রুলড", "A5 plain|এ-ফাইভ সাদা", "A4 plain|এ-ফোর সাদা")),
    ("STATIONERY", "CONSUMABLE", "PCS", "BOX", "Ball Pen", "বলপয়েন্ট কলম", ("Blue|নীল", "Black|কালো", "Red|লাল")),
    ("STATIONERY", "CONSUMABLE", "PCS", "BOX", "Gel Pen", "জেল কলম", ("Blue|নীল", "Black|কালো")),
    ("STATIONERY", "CONSUMABLE", "PCS", "BOX", "Marker Pen", "মার্কার কলম", ("Black|কালো", "Blue|নীল", "Red|লাল", "Green|সবুজ")),
    ("STATIONERY", "CONSUMABLE", "PCS", "BOX", "Highlighter", "হাইলাইটার", ("Yellow|হলুদ", "Pink|গোলাপি", "Green|সবুজ", "Orange|কমলা")),
    ("STATIONERY", "CONSUMABLE", "PCS", "BOX", "Pencil", "পেন্সিল", ("HB|এইচবি", "2B|টু-বি")),
    ("STATIONERY", "CONSUMABLE", "PCS", "BOX", "Eraser", "ইরেজার", ("Small|ছোট", "Large|বড়")),
    ("STATIONERY", "CONSUMABLE", "PCS", None, "Stapler", "স্ট্যাপলার", ("Small|ছোট", "Medium|মাঝারি", "Heavy duty|ভারী")),
    ("STATIONERY", "CONSUMABLE", "BOX", None, "Staple Pins", "স্ট্যাপল পিন", ("No. 10|10 নম্বর", "24/6|24/6", "23/10|23/10")),
    ("STATIONERY", "CONSUMABLE", "BOX", None, "Paper Clip", "পেপার ক্লিপ", ("28 mm|28 মিমি", "33 mm|33 মিমি", "50 mm|50 মিমি")),
    ("STATIONERY", "CONSUMABLE", "BOX", None, "Binder Clip", "বাইন্ডার ক্লিপ", ("19 mm|19 মিমি", "25 mm|25 মিমি", "32 mm|32 মিমি", "51 mm|51 মিমি")),
    ("STATIONERY", "CONSUMABLE", "PCS", None, "Scissors", "কাঁচি", ("Small|ছোট", "Large|বড়")),
    ("STATIONERY", "CONSUMABLE", "ROLL", None, "Adhesive Tape", "আঠালো টেপ", ("Clear|স্বচ্ছ", "Double-sided|দুই পাশের", "Masking|মাস্কিং", "Packing|প্যাকিং")),
    ("STATIONERY", "CONSUMABLE", "PCS", None, "Glue Stick", "গ্লু স্টিক", ("8 g|8 গ্রাম", "21 g|21 গ্রাম", "40 g|40 গ্রাম")),
    ("STATIONERY", "CONSUMABLE", "PCS", None, "Ruler", "স্কেল", ("15 cm|15 সেমি", "30 cm|30 সেমি")),
    ("STATIONERY", "CONSUMABLE", "PCS", None, "Punch Machine", "পাঞ্চ মেশিন", ("2-hole|দুই ছিদ্র", "Heavy duty|ভারী")),
    ("STATIONERY", "CONSUMABLE", "PCS", None, "Stamp Pad", "স্ট্যাম্প প্যাড", ("Blue|নীল", "Red|লাল", "Black|কালো")),
    ("STATIONERY", "ASSET", "PCS", None, "Calculator", "ক্যালকুলেটর", ("Basic|সাধারণ", "Scientific|বৈজ্ঞানিক")),
    ("COMPUTERS", "ASSET", "PCS", None, "Laptop", "ল্যাপটপ", ("14 inch i3|14 ইঞ্চি আই3", "14 inch i5|14 ইঞ্চি আই5", "15 inch i7|15 ইঞ্চি আই7")),
    ("COMPUTERS", "ASSET", "PCS", None, "Desktop Computer", "ডেস্কটপ কম্পিউটার", ("i3|আই3", "i5|আই5", "i7|আই7")),
    ("COMPUTERS", "ASSET", "PCS", None, "Monitor", "মনিটর", ("19 inch|19 ইঞ্চি", "22 inch|22 ইঞ্চি", "24 inch|24 ইঞ্চি", "27 inch|27 ইঞ্চি")),
    ("COMPUTERS", "ASSET", "PCS", None, "Keyboard", "কিবোর্ড", ("Wired|তারযুক্ত", "Wireless|তারবিহীন")),
    ("COMPUTERS", "ASSET", "PCS", None, "Mouse", "মাউস", ("Wired|তারযুক্ত", "Wireless|তারবিহীন", "Optical|অপটিক্যাল")),
    ("COMPUTERS", "ASSET", "PCS", None, "UPS", "ইউপিএস", ("650 VA|650 ভিএ", "1 kVA|1 কেভিএ", "2 kVA|2 কেভিএ")),
    ("COMPUTERS", "ASSET", "PCS", None, "External Hard Disk", "এক্সটার্নাল হার্ড ডিস্ক", ("1 TB|1 টিবি", "2 TB|2 টিবি")),
    ("COMPUTERS", "ASSET", "PCS", None, "USB Flash Drive", "ইউএসবি ফ্ল্যাশ ড্রাইভ", ("16 GB|16 জিবি", "32 GB|32 জিবি", "64 GB|64 জিবি", "128 GB|128 জিবি")),
    ("COMPUTERS", "ASSET", "PCS", None, "Webcam", "ওয়েবক্যাম", ("HD|এইচডি", "Full HD|ফুল এইচডি")),
    ("NETWORK", "ASSET", "PCS", None, "ONU Router", "ওএনইউ রাউটার", ("Single-band|সিঙ্গেল ব্যান্ড", "Dual-band|ডুয়াল ব্যান্ড")),
    ("NETWORK", "ASSET", "PCS", None, "Wi-Fi Router", "ওয়াই-ফাই রাউটার", ("AC1200|এসি1200", "AX1800|এএক্স1800", "AX3000|এএক্স3000")),
    ("NETWORK", "ASSET", "PCS", None, "Network Switch", "নেটওয়ার্ক সুইচ", ("8-port|8 পোর্ট", "16-port|16 পোর্ট", "24-port|24 পোর্ট", "48-port|48 পোর্ট")),
    ("NETWORK", "SPARE", "PCS", None, "Patch Panel", "প্যাচ প্যানেল", ("24-port|24 পোর্ট", "48-port|48 পোর্ট")),
    ("NETWORK", "ASSET", "PCS", None, "Access Point", "অ্যাক্সেস পয়েন্ট", ("Indoor|ইনডোর", "Outdoor|আউটডোর")),
    ("PRINTING", "SPARE", "PCS", None, "Toner Cartridge", "টোনার কার্টিজ", ("HP 12A|এইচপি 12এ", "HP 85A|এইচপি 85এ", "HP 78A|এইচপি 78এ", "Canon 337|ক্যানন 337", "Samsung 104|স্যামসাং 104")),
    ("PRINTING", "CONSUMABLE", "ML", None, "Ink Bottle", "কালির বোতল", ("Black|কালো", "Cyan|সায়ান", "Magenta|ম্যাজেন্টা", "Yellow|হলুদ")),
    ("PRINTING", "SPARE", "PCS", None, "Drum Unit", "ড্রাম ইউনিট", ("HP 12A|এইচপি 12এ", "HP 85A|এইচপি 85এ", "Canon 337|ক্যানন 337")),
    ("CABLES", "CONSUMABLE", "M", None, "Copper Cable", "কপার ক্যাবল", ("1.5 sq mm|1.5 বর্গ মিমি", "2.5 sq mm|2.5 বর্গ মিমি", "4 sq mm|4 বর্গ মিমি", "6 sq mm|6 বর্গ মিমি")),
    ("CABLES", "CONSUMABLE", "M", None, "LAN Cable Cat6", "ল্যান ক্যাবল ক্যাট6", ("Indoor|ইনডোর", "Outdoor|আউটডোর")),
    ("CABLES", "CONSUMABLE", "PCS", None, "HDMI Cable", "এইচডিএমআই ক্যাবল", ("1.5 m|1.5 মিটার", "3 m|3 মিটার", "5 m|5 মিটার")),
    ("ELECTRICAL", "CONSUMABLE", "PCS", None, "Extension Board", "এক্সটেনশন বোর্ড", ("4-socket|4 সকেট", "6-socket|6 সকেট")),
    ("ELECTRICAL", "CONSUMABLE", "PCS", None, "LED Bulb", "এলইডি বাল্ব", ("9 W|9 ওয়াট", "12 W|12 ওয়াট", "18 W|18 ওয়াট")),
    ("ELECTRICAL", "CONSUMABLE", "PCS", None, "Tube Light", "টিউব লাইট", ("18 W|18 ওয়াট", "36 W|36 ওয়াট")),
    ("ELECTRICAL", "SPARE", "PCS", None, "Circuit Breaker", "সার্কিট ব্রেকার", ("16 A|16 অ্যাম্প", "32 A|32 অ্যাম্প", "63 A|63 অ্যাম্প")),
    ("ELECTRICAL", "SPARE", "PCS", None, "Switch Socket", "সুইচ সকেট", ("1-gang|1 গ্যাং", "2-gang|2 গ্যাং")),
    ("PAPER", "CONSUMABLE", "ROLL", None, "Thermal Paper Roll", "থার্মাল পেপার রোল", ("57 mm|57 মিমি", "80 mm|80 মিমি")),
    ("PAPER", "CONSUMABLE", "REAM", None, "Continuous Form Paper", "কন্টিনিউয়াস ফর্ম পেপার", ("2-ply|দুই স্তর", "3-ply|তিন স্তর")),
    ("PAPER", "CONSUMABLE", "PCS", None, "Cardboard Sheet", "কার্ডবোর্ড শিট", ("White|সাদা", "Coloured|রঙিন")),
    ("PAPER", "CONSUMABLE", "SET", None, "Index Divider", "ইনডেক্স ডিভাইডার", ("5-part|5 ভাগ", "10-part|10 ভাগ")),
    ("PAPER", "CONSUMABLE", "PCS", None, "Binding Cover", "বাইন্ডিং কভার", ("Clear|স্বচ্ছ", "Black|কালো")),
    ("STATIONERY", "CONSUMABLE", "PCS", "BOX", "Whiteboard Marker", "হোয়াইটবোর্ড মার্কার", ("Black|কালো", "Blue|নীল", "Red|লাল", "Green|সবুজ")),
    ("STATIONERY", "CONSUMABLE", "PCS", None, "Board Duster", "বোর্ড ডাস্টার", ("Standard|সাধারণ", "Small|ছোট")),
    ("STATIONERY", "CONSUMABLE", "PCS", None, "Pen Stand", "কলমদানি", ("Plastic|প্লাস্টিক", "Metal|ধাতব")),
    ("STATIONERY", "CONSUMABLE", "PCS", None, "Date Stamp", "তারিখের সিল", ("Self-inking|সেল্ফ ইঙ্কিং", "Manual|ম্যানুয়াল")),
    ("STATIONERY", "CONSUMABLE", "BOX", None, "Rubber Band", "রাবার ব্যান্ড", ("Small|ছোট", "Large|বড়")),
    ("COMPUTERS", "ASSET", "PCS", None, "Laptop Bag", "ল্যাপটপ ব্যাগ", ("14 inch|14 ইঞ্চি", "15 inch|15 ইঞ্চি")),
    ("COMPUTERS", "SPARE", "PCS", None, "Laptop Charger", "ল্যাপটপ চার্জার", ("65 W|65 ওয়াট", "90 W|90 ওয়াট")),
    ("COMPUTERS", "CONSUMABLE", "PCS", None, "Mouse Pad", "মাউস প্যাড", ("Standard|সাধারণ", "Large|বড়")),
    ("COMPUTERS", "ASSET", "PCS", None, "Headset", "হেডসেট", ("Wired|তারযুক্ত", "Wireless|তারবিহীন")),
    ("COMPUTERS", "ASSET", "PCS", None, "Speaker", "স্পিকার", ("2.0|2.0", "2.1|2.1")),
    ("NETWORK", "CONSUMABLE", "BOX", None, "RJ45 Connector", "আরজে45 কানেক্টর", ("Cat6|ক্যাট6",)),
    ("NETWORK", "SPARE", "PCS", None, "Fibre Patch Cord", "ফাইবার প্যাচ কর্ড", ("1 m|1 মিটার", "3 m|3 মিটার", "5 m|5 মিটার")),
    ("NETWORK", "SPARE", "PCS", None, "SFP Module", "এসএফপি মডিউল", ("1G|1জি", "10G|10জি")),
    ("NETWORK", "ASSET", "PCS", None, "Network Rack", "নেটওয়ার্ক র‍্যাক", ("6U|6ইউ", "9U|9ইউ", "12U|12ইউ")),
    ("NETWORK", "ASSET", "PCS", None, "Cable Tester", "ক্যাবল টেস্টার", ("Basic|সাধারণ", "Advanced|উন্নত")),
    ("PRINTING", "SPARE", "PCS", None, "Ribbon Cartridge", "রিবন কার্টিজ", ("LQ-310|এলকিউ-310", "LX-300|এলএক্স-300")),
    ("PRINTING", "SPARE", "PCS", None, "Fuser Unit", "ফিউজার ইউনিট", ("HP 12A|এইচপি 12এ", "Canon 337|ক্যানন 337")),
    ("PRINTING", "CONSUMABLE", "ROLL", None, "Label Roll", "লেবেল রোল", ("50 x 25 mm|50 x 25 মিমি", "100 x 50 mm|100 x 50 মিমি")),
    ("CABLES", "CONSUMABLE", "PCS", None, "Power Cord", "পাওয়ার কর্ড", ("1.5 m|1.5 মিটার", "3 m|3 মিটার")),
    ("CABLES", "CONSUMABLE", "PCS", None, "VGA Cable", "ভিজিএ ক্যাবল", ("1.5 m|1.5 মিটার", "5 m|5 মিটার")),
    ("CABLES", "CONSUMABLE", "PCS", None, "USB Cable", "ইউএসবি ক্যাবল", ("Type-A to B|টাইপ-এ থেকে বি", "Type-C|টাইপ-সি")),
    ("CABLES", "CONSUMABLE", "M", None, "Conduit Pipe", "কন্ডুইট পাইপ", ("20 mm|20 মিমি", "25 mm|25 মিমি")),
    ("ELECTRICAL", "ASSET", "PCS", None, "Ceiling Fan", "সিলিং ফ্যান", ("48 inch|48 ইঞ্চি", "56 inch|56 ইঞ্চি")),
    ("ELECTRICAL", "SPARE", "PCS", None, "Wall Socket", "ওয়াল সকেট", ("5 A|5 অ্যাম্প", "15 A|15 অ্যাম্প")),
    ("ELECTRICAL", "SPARE", "PCS", None, "Fuse", "ফিউজ", ("10 A|10 অ্যাম্প", "20 A|20 অ্যাম্প")),
    ("ELECTRICAL", "CONSUMABLE", "ROLL", None, "Insulation Tape", "ইনসুলেশন টেপ", ("Black|কালো", "Red|লাল")),
)  # fmt: skip

# code, label_en, label_bn, data type, item type code (None = every item), choices, searchable
CUSTOM_FIELDS = (
    ("warranty_months", "Warranty (months)", "ওয়ারেন্টি (মাস)", "NUMBER", "ASSET", None, False),
    ("grade", "Grade", "গ্রেড", "CHOICE", None, ({"value": "A", "label_en": "A", "label_bn": "এ"}, {"value": "B", "label_en": "B", "label_bn": "বি"}), False),
    ("pack_note", "Pack note", "প্যাকের তথ্য", "TEXT", None, None, True),
)  # fmt: skip


def _seed_fields(
    organization: Organization, types: dict[str, ItemType]
) -> tuple[dict[str, CustomFieldDefinition], int]:
    fields, created = {}, 0
    for order, (code, label_en, label_bn, kind, type_code, choices, searchable) in enumerate(CUSTOM_FIELDS):
        field, made = CustomFieldDefinition.objects.get_or_create(
            organization=organization, entity="ITEM", code=code,
            defaults={
                "label_en": label_en, "label_bn": label_bn, "data_type": kind, "is_searchable": searchable,
                "item_type": types[type_code] if type_code else None, "choices": list(choices or []),
                "sort_order": order,
            },
        )  # fmt: skip
        fields[code], created = field, created + made
    return fields, created


def _seed_items(organization: Organization, units: dict[str, UOM], categories: dict[str, Category]) -> tuple[int, int]:
    types = {t.code: t for t in ItemType.objects.filter(organization=organization)}
    fields, created = _seed_fields(organization, types)
    known = set(Item.objects.filter(organization=organization).values_list("name_en", flat=True))
    existing, position = 0, 0
    with transaction.atomic():
        for category_code, type_code, base, purchase, name_en, name_bn, variants in LINES:
            category, kind = categories[category_code], types[type_code]
            for variant in variants:
                suffix_en, suffix_bn = variant.split("|")
                position += 1
                if f"{name_en} {suffix_en}" in known:
                    existing += 1
                    continue
                item = Item.objects.create(
                    organization=organization,
                    code=services.next_sku(organization, category.sku_prefix),
                    name_en=f"{name_en} {suffix_en}", name_bn=f"{name_bn} {suffix_bn}",
                    category=category, item_type=kind, base_uom=units[base],
                    purchase_uom=units[purchase or base], issue_uom=units[base],
                    tracking_mode=kind.default_tracking_mode, is_returnable=kind.is_returnable_default,
                    legacy_code=f"PL-{position:04d}" if position % 3 == 0 else None,
                )  # fmt: skip
                created += 1
                _seed_values(organization, item, fields, position)
    return created, existing


def _seed_values(
    organization: Organization, item: Item, fields: dict[str, CustomFieldDefinition], position: int
) -> None:
    """Warranty on the assets, a grade on every fifth item, a pack note on every seventh."""
    values: list[tuple[str, object, str]] = []
    if item.item_type.code == "ASSET":
        months = (12, 24, 36)[position % 3]
        values.append(("warranty_months", str(months), str(months)))
    if position % 5 == 0:
        values.append(("grade", "A", "A A এ"))
    if position % 7 == 0:
        values.append(("pack_note", "Sealed carton", "Sealed carton"))
    for code, value, text in values:
        CustomFieldValue.objects.create(
            organization=organization, definition=fields[code], entity_id=item.pk, value=value, value_text=text
        )


def _seed_organization(organization: Organization) -> tuple[int, int]:
    created = existing = 0
    units: dict[str, UOM] = {}
    for code, name_en, name_bn, symbol, uom_class, decimals in UNITS:
        unit, made = UOM.objects.get_or_create(
            organization=organization,
            code=code,
            defaults={
                "name_en": name_en, "name_bn": name_bn, "symbol": symbol, "uom_class": uom_class,
                "decimals_allowed": decimals,
            },
        )  # fmt: skip
        units[code] = unit
        created, existing = created + made, existing + (not made)
    for from_code, to_code, factor in CONVERSIONS:
        _, made = UOMConversion.objects.get_or_create(
            organization=organization, from_uom=units[from_code], to_uom=units[to_code], item=None,
            defaults={"factor": Decimal(factor)},
        )  # fmt: skip
        created, existing = created + made, existing + (not made)
    categories: dict[str, Category] = {}
    for code, name_en, name_bn, parent_code, prefix in CATEGORIES:
        parent = categories.get(parent_code) if parent_code else None
        category, made = Category.objects.get_or_create(
            organization=organization,
            code=code,
            defaults={"name_en": name_en, "name_bn": name_bn, "parent": parent, "sku_prefix": prefix},
        )
        if made:
            category.path = f"{parent.path if parent else '/'}{category.pk}/"
            category.save(update_fields=["path"])
        elif not category.sku_prefix:  # a category made by 3.1 gets its prefix
            category.sku_prefix = prefix
            category.save(update_fields=["sku_prefix"])
        categories[code] = category
        created, existing = created + made, existing + (not made)
    for code, name_en, name_bn, tracking, returnable in ITEM_TYPES:
        _, made = ItemType.objects.get_or_create(
            organization=organization, code=code,
            defaults={
                "name_en": name_en, "name_bn": name_bn, "default_tracking_mode": tracking,
                "is_returnable_default": returnable, "default_uom": units["PCS"],
            },
        )  # fmt: skip
        created, existing = created + made, existing + (not made)
    items_made, items_there = _seed_items(organization, units, categories)
    return created + items_made, existing + items_there


def _reset(ctx: SeedContext) -> int:
    removed = 0
    demo = {"organization__code__in": ("SPECTRUM-DEMO", "DEMO-2")}
    for model in (CustomFieldValue, CustomFieldDefinition, SkuCounter, UOMConversion, Item, ItemType):
        removed += model.objects.filter(**demo).delete()[0]
    for category in Category.objects.filter(**demo).order_by("-path"):  # children first: the parent link is PROTECT
        removed += category.delete()[0]
    return removed + UOM.objects.filter(**demo).delete()[0]


@seeder("masterdata", order=30, reset=_reset)
def seed_masterdata(ctx: SeedContext) -> SeedResult:
    created = existing = 0
    for organization in Organization.objects.filter(code__in=("SPECTRUM-DEMO", "DEMO-2")):
        made, there = _seed_organization(organization)
        created, existing = created + made, existing + there
    return SeedResult(created=created, existing=existing)


# ---------------------------------------------------------------- suppliers and parties (3.3)
# code, name_en, name_bn, contact person, rating, payment terms (a custom field)
SUPPLIERS = (
    ("SUP-0001", "Dhaka Stationery House", "ঢাকা স্টেশনারি হাউস", "Rafiq Ahmed", 5, "NET30"),
    ("SUP-0002", "Padma Paper Mills", "পদ্মা পেপার মিলস", "Nasima Begum", 4, "NET30"),
    ("SUP-0003", "Meghna Office Supplies", "মেঘনা অফিস সাপ্লাইজ", "Kamal Hossain", 4, "NET15"),
    ("SUP-0004", "Karnaphuli Computers", "কর্ণফুলী কম্পিউটার্স", "Tanvir Rahman", 5, "NET30"),
    ("SUP-0005", "Jamuna Networks", "যমুনা নেটওয়ার্কস", "Sabbir Hasan", 4, "ADVANCE"),
    ("SUP-0006", "Surma Printing Solutions", "সুরমা প্রিন্টিং সলিউশনস", "Farhana Akter", 3, "NET15"),
    ("SUP-0007", "Buriganga Electricals", "বুড়িগঙ্গা ইলেকট্রিক্যালস", "Mizanur Rahman", 4, "NET30"),
    ("SUP-0008", "Rupsha Cables Ltd", "রূপসা ক্যাবলস লিমিটেড", "Shahidul Islam", 5, "NET30"),
    ("SUP-0009", "Teesta Toner Centre", "তিস্তা টোনার সেন্টার", "Rokeya Khatun", 3, "ADVANCE"),
    ("SUP-0010", "Shitalakshya Furniture", "শীতলক্ষ্যা ফার্নিচার", "Abdul Karim", 4, "NET30"),
    ("SUP-0011", "Brahmaputra Hardware", "ব্রহ্মপুত্র হার্ডওয়্যার", "Jahangir Alam", 3, "NET15"),
    ("SUP-0012", "Kirtankhola Power Systems", "কীর্তনখোলা পাওয়ার সিস্টেমস", "Salma Parvin", 4, "NET30"),
    ("SUP-0013", "Gumti Safety Supplies", "গোমতী সেফটি সাপ্লাইজ", "Anwar Hossain", 5, "NET15"),
    ("SUP-0014", "Halda Packaging", "হালদা প্যাকেজিং", "Monirul Islam", 3, "NET15"),
    ("SUP-0015", "Sundarban Traders", "সুন্দরবন ট্রেডার্স", "Delwar Hossain", 4, "ADVANCE"),
)  # fmt: skip
SUPPLIER_FIELDS_DEMO = (
    ("trade_licence", "Trade licence no.", "ট্রেড লাইসেন্স নম্বর", "TEXT", None, True),
    ("payment_terms", "Payment terms", "পরিশোধের শর্ত", "CHOICE",
     ({"value": "NET15", "label_en": "Net 15 days", "label_bn": "১৫ দিন"},
      {"value": "NET30", "label_en": "Net 30 days", "label_bn": "৩০ দিন"},
      {"value": "ADVANCE", "label_en": "Advance payment", "label_bn": "অগ্রিম পরিশোধ"}), False),
)  # fmt: skip

# code, name_en, name_bn, party type, address
EXTERNAL_PARTIES = (
    ("Chattogram Port Site Office", "চট্টগ্রাম বন্দর সাইট অফিস", "CUSTOMER", "Port Connecting Road, Chattogram"),
    ("Sylhet Field Camp", "সিলেট ফিল্ড ক্যাম্প", "CUSTOMER", "Zindabazar, Sylhet"),
    ("Rajshahi Regional Project", "রাজশাহী আঞ্চলিক প্রকল্প", "CUSTOMER", "Shaheb Bazar, Rajshahi"),
    ("Khulna Service Point", "খুলনা সার্ভিস পয়েন্ট", "CUSTOMER", "Sonadanga, Khulna"),
    ("Cumilla Substation Site", "কুমিল্লা সাবস্টেশন সাইট", "CUSTOMER", "Kandirpar, Cumilla"),
    ("Bengal Civil Works", "বেঙ্গল সিভিল ওয়ার্কস", "CONTRACTOR", "Tejgaon, Dhaka"),
    ("Shahin Electric Services", "শাহীন ইলেকট্রিক সার্ভিসেস", "CONTRACTOR", "Mirpur, Dhaka"),
    ("Visiting auditor", "পরিদর্শনকারী নিরীক্ষক", "EXTERNAL_PERSON", ""),
)  # fmt: skip


def _supplier_fields(organization: Organization) -> dict[str, CustomFieldDefinition]:
    fields = {}
    for order, (code, label_en, label_bn, kind, choices, unique) in enumerate(SUPPLIER_FIELDS_DEMO):
        fields[code], _ = CustomFieldDefinition.objects.get_or_create(
            organization=organization, entity="SUPPLIER", code=code,
            defaults={
                "label_en": label_en, "label_bn": label_bn, "data_type": kind, "choices": list(choices or []),
                "is_unique": unique, "is_searchable": True, "sort_order": order,
            },
        )  # fmt: skip
    return fields


def _reset_suppliers(ctx: SeedContext) -> int:
    demo = {"organization__code__in": ("SPECTRUM-DEMO", "DEMO-2")}
    suppliers = Supplier.objects.filter(**demo)
    removed = CustomFieldValue.objects.filter(entity_id__in=suppliers.values("pk")).delete()[0]
    removed += CustomFieldDefinition.objects.filter(entity="SUPPLIER", **demo).delete()[0]
    return removed + suppliers.delete()[0]


@seeder("suppliers", order=32, reset=_reset_suppliers)
def seed_suppliers(ctx: SeedContext) -> SeedResult:
    created = existing = 0
    for organization in Organization.objects.filter(code__in=("SPECTRUM-DEMO", "DEMO-2")):
        fields = _supplier_fields(organization)
        for number, (code, name_en, name_bn, contact, rating, terms) in enumerate(SUPPLIERS, start=1):
            supplier, made = Supplier.objects.get_or_create(
                organization=organization, code=code,
                defaults={
                    "name_en": name_en, "name_bn": name_bn, "contact_person": contact, "rating": rating,
                    "phone": f"+88029{number:07d}", "mobile": f"+88017{number:08d}",
                    "email": f"sales{number}@supplier.demo.invalid", "address": "Dhaka, Bangladesh",
                    "tin": f"1000000{number:05d}", "bin_no": f"2000000{number:06d}",
                },
            )  # fmt: skip
            created, existing = created + made, existing + (not made)
            if made:
                for field, value in (
                    ("payment_terms", terms),
                    ("trade_licence", f"TL-{organization.code[:4]}-{number:04d}"),
                ):
                    CustomFieldValue.objects.create(
                        organization=organization,
                        definition=fields[field],
                        entity_id=supplier.pk,
                        value=value,
                        value_text=value,
                    )
    return SeedResult(created=created, existing=existing)


def _reset_parties(ctx: SeedContext) -> int:
    return Party.objects.filter(organization__code__in=("SPECTRUM-DEMO", "DEMO-2")).delete()[0]


@seeder("parties", order=35, reset=_reset_parties)
def seed_parties(ctx: SeedContext) -> SeedResult:
    """Every organization unit and every employee is a party (made through `party_for`, as a stock document would),
    plus customers and sites, two contractors and one external person for each demo organization."""
    created = existing = 0
    for organization in Organization.objects.filter(code__in=("SPECTRUM-DEMO", "DEMO-2")):
        for record in (
            *OrgUnit.objects.filter(organization=organization),
            *Employee.objects.filter(organization=organization),
        ):
            column = "employee" if isinstance(record, Employee) else "org_unit"
            known = Party.objects.filter(organization=organization, **{column: record}).exists()
            services.party_for(record)
            created, existing = created + (not known), existing + known
        for name_en, name_bn, party_type, address in EXTERNAL_PARTIES:
            _, made = Party.objects.get_or_create(
                organization=organization, party_type=party_type, name_en=name_en,
                defaults={"name_bn": name_bn, "address": address},
            )  # fmt: skip
            created, existing = created + made, existing + (not made)
    return SeedResult(created=created, existing=existing)


# Makes of one item: what takes the demonstration catalogue to about a thousand items (8.7).
MAKES = (("Spectrum", "স্পেকট্রাম"), ("Padma", "পদ্মা"), ("Meghna", "মেঘনা"), ("Jamuna", "যমুনা"))
CATALOGUE_SIZE = 1000


@seeder("catalogue", order=36, story=True)
def seed_catalogue(ctx: SeedContext) -> SeedResult:
    organization = Organization.objects.filter(code="SPECTRUM-DEMO").first()
    if organization is None:
        return SeedResult()
    units = {x.code: x for x in UOM.objects.for_org(organization)}
    categories = {x.code: x for x in Category.objects.for_org(organization)}
    types = {x.code: x for x in ItemType.objects.for_org(organization)}
    there = set(Item.objects.for_org(organization).values_list("name_en", flat=True))
    existing, missing = len(there), CATALOGUE_SIZE - len(there)
    wanted = ((make, line, variant.split("|")) for make in MAKES for line in LINES for variant in line[6])
    created = 0
    with transaction.atomic():
        for (make_en, make_bn), (category_code, type_code, base, purchase, name_en, name_bn, _), (en, bn) in wanted:
            full = f"{make_en} {name_en} {en}"
            if created >= missing or full in there:
                continue
            category, kind = categories[category_code], types[type_code]
            Item.objects.create(
                organization=organization, code=services.next_sku(organization, category.sku_prefix),
                name_en=full, name_bn=f"{make_bn} {name_bn} {bn}", category=category, item_type=kind,
                base_uom=units[base], purchase_uom=units[purchase or base], issue_uom=units[base],
                tracking_mode=kind.default_tracking_mode, is_returnable=kind.is_returnable_default,
                standard_cost=Decimal(50 + (created * 37) % 950),
            )  # fmt: skip
            created += 1
    return SeedResult(created=created, existing=existing)
