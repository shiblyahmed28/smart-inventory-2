"""Labels (7.1): the pictures decode, the PDF carries the text, and the endpoints keep scope and organization."""

from __future__ import annotations

import io
import uuid
from typing import Any

import pypdf
import pypdfium2
import pytest
import zxingcpp
from PIL import Image

from apps.identification.adapters import MockLabelPrinter
from apps.identification.models import LabelPrintJob, LabelTemplate
from apps.identification.services import codes, printing, templates
from apps.inventory import selectors as inventory_selectors
from apps.inventory.services import units
from apps.inventory.tests.world import build_world
from apps.warehouses import services as wh
from core.organizations.tests.fixtures import client_for, grant

pytestmark = pytest.mark.django_db

PRINT, MANAGE = "identification.label.print", "identification.template.manage"
TEMPLATES, PRINTS = "/api/v1/label-templates/", "/api/v1/labels/print/"


@pytest.fixture
def world(two_orgs):
    templates.ensure_default_templates(two_orgs.a.organization)
    return build_world(two_orgs.a.user, two_orgs.a.organization)


def template(world, code: str = "LARGE") -> LabelTemplate:
    return LabelTemplate.objects.for_org(world.org).get(code=code)


def decoded(png: bytes) -> set[str]:
    return {x.text for x in zxingcpp.read_barcodes(Image.open(io.BytesIO(png)))}


def page_values(pdf: bytes) -> set[str]:
    """What a scanner would read off the printed pages."""
    found: set[str] = set()
    for page in pypdfium2.PdfDocument(pdf):
        found |= {x.text for x in zxingcpp.read_barcodes(page.render(scale=6).to_pil())}
    return found


def request(world, *targets: tuple[str, Any], code: str = "LARGE", **extra: Any) -> dict[str, Any]:
    return {
        "template": str(template(world, code).pk),
        "targets": [{"type": kind, "id": str(pk)} for kind, pk in targets],
        **extra,
    }


def limited(two_orgs, *permissions: str, warehouses: list[uuid.UUID]):
    user = two_orgs.new_user()
    grant(user, two_orgs.a.organization, list(permissions), "WAREHOUSES", default_warehouses=warehouses)
    return client_for(user, two_orgs.a.organization)


@pytest.mark.parametrize("value", ["INV-2026-000001", "LOC-0123456789AB", "ITM-00001"])
def test_code128_and_qr_decode_back_to_the_same_value(value):
    assert decoded(codes.code128_png(value)) == {value}
    payload = codes.qr_payload("UNIT", value)
    assert payload == f"SI:UNIT:{value}" and decoded(codes.qr_png(payload)) == {payload}


@pytest.mark.parametrize("code", ["SMALL", "LARGE", "A4-3X8"])
def test_the_codes_on_the_printed_page_scan(world, code):
    rendered, _ = printing.print_labels(
        world.actor, world.org, template(world, code), [printing.Target("ITEM", world.item.pk)], "PDF"
    )
    wanted = {world.item.code} | ({f"SI:ITEM:{world.item.code}"} if code == "LARGE" else set())
    assert page_values(rendered.content) == wanted


def test_bangla_text_can_be_taken_from_the_pdf(two_orgs, world):
    item = world.new_item("Rice", name_bn="চাল")
    response = two_orgs.a.client.post(PRINTS, request(world, ("ITEM", item.pk)), format="json")
    assert response.status_code == 200 and response["Content-Type"] == "application/pdf"
    text = pypdf.PdfReader(io.BytesIO(response.content)).pages[0].extract_text()
    assert "চাল" in text and "Rice" in text and item.code in text


def test_a_sheet_takes_24_labels_a_page_and_copies_repeat(world):
    rendered, job = printing.print_labels(
        world.actor, world.org, template(world, "A4-3X8"), [printing.Target("ITEM", world.item.pk)], "PDF", copies=25
    )
    assert job.label_count == 25 and len(pypdf.PdfReader(io.BytesIO(rendered.content)).pages) == 2


def test_every_kind_of_target_gets_its_barcode_and_zpl(two_orgs, world):
    lotted = world.new_item("Milk", tracking_mode="LOT")
    lot = units.create_lot(world.actor, world.org, {"item": lotted.pk, "lot_no": "L^1"})
    serial = world.new_item("Laptop", tracking_mode="SERIALIZED")
    world.post("RECEIPT", world.line(1, item=serial, target=world.a, serial_no="SN-1"))
    unit = inventory_selectors.identifiers(world.org).get(target_type="UNIT")
    body = request(world, ("LOT", lot.pk), ("UNIT", unit.target_id), ("LOCATION", world.a.pk), format="ZPL")
    response = two_orgs.a.client.post(PRINTS, body, format="json")
    assert response.status_code == 200, response.content
    zpl = response.content.decode()
    assert zpl.count("^XA") == 3 and f"LOT-{lot.pk.hex[-12:].upper()}" in zpl and unit.value in zpl
    assert "L^1" not in zpl and "L_5E1" in zpl  # data cannot start a command
    job = LabelPrintJob.objects.get()
    assert job.label_count == 3 and job.created_by == world.actor


def test_printing_an_item_makes_one_internal_barcode_once(world):
    for _ in range(2):
        printing.print_labels(
            world.actor, world.org, template(world), [printing.Target("ITEM", world.item.pk)], "ZPL"
        )  # fmt: skip
    (row,) = inventory_selectors.identifiers(world.org).filter(target_type="ITEM")
    assert row.value == world.item.code and row.is_internal and row.is_primary


def test_a_supplier_barcode_that_is_taken_is_refused(two_orgs, world):
    body = {"target_type": "ITEM", "target_id": str(world.item.pk), "technology": "BARCODE", "value": "8901030865278"}
    client = two_orgs.a.client
    assert client.post("/api/v1/identifiers/", body, format="json").status_code == 201
    again = client.post("/api/v1/identifiers/", body | {"target_id": str(world.other.pk)}, format="json")
    assert again.status_code == 409 and again.json()["error"]["code"] == "duplicate_identifier"
    # the item's own barcode takes over as the primary one when a label first needs it (D-062)
    printing.print_labels(world.actor, world.org, template(world), [printing.Target("ITEM", world.item.pk)], "ZPL")
    primary = inventory_selectors.identifiers(world.org).get(target_id=world.item.pk, is_primary=True)
    assert primary.is_internal


def test_permission_scope_and_organization(two_orgs, world):
    body = request(world, ("LOCATION", world.a.pk))
    nobody = limited(two_orgs, "masterdata.item.view", warehouses=[world.warehouse.pk])
    assert nobody.post(PRINTS, body, format="json").status_code == 403
    assert nobody.get(TEMPLATES).status_code == 403
    assert nobody.get("/api/v1/labels/jobs/").status_code == 403
    assert nobody.post("/api/v1/labels/preview/", {}, format="json").status_code == 403
    far = wh.create_warehouse(world.actor, world.org, {"code": "WH-Z", "name_en": "Far"})
    outsider = limited(two_orgs, PRINT, warehouses=[far.pk])
    assert outsider.post(PRINTS, body, format="json").status_code == 404
    routers = world.new_item("ONU-9", tracking_mode="SERIALIZED")
    made = world.post("RECEIPT", world.line(1, item=routers, target=world.a))
    unit = request(world, ("UNIT", made.transaction.lines.get().unit_id))
    assert outsider.post(PRINTS, unit, format="json").status_code == 404
    assert two_orgs.b.client.post(PRINTS, body, format="json").status_code == 404
    templates.ensure_default_templates(two_orgs.b.organization)
    theirs = LabelTemplate.objects.for_org(two_orgs.b.organization)[0]
    foreign = body | {"template": str(theirs.pk)}
    assert two_orgs.a.client.post(PRINTS, foreign, format="json").status_code == 404
    assert two_orgs.a.client.get(f"{TEMPLATES}{theirs.pk}/").status_code == 404
    assert not LabelPrintJob.objects.exists()
    printer = limited(two_orgs, PRINT, warehouses=[world.warehouse.pk])
    assert printer.post(PRINTS, body, format="json").status_code == 200
    assert printer.get("/api/v1/labels/jobs/").json()["count"] == 1
    assert outsider.get("/api/v1/labels/jobs/").json()["count"] == 0
    assert two_orgs.a.client.get("/api/v1/labels/jobs/").json()["count"] == 1
    assert two_orgs.b.client.get("/api/v1/labels/jobs/").json()["count"] == 0


def test_invalid_requests_are_400(two_orgs, world):
    client = two_orgs.a.client
    for body in (
        request(world),
        request(world, ("ITEM", world.item.pk), copies=0),
        request(world, ("PERSON", world.item.pk)),
        request(world, ("ITEM", world.item.pk), format="DOC"),
    ):
        assert client.post(PRINTS, body, format="json").status_code == 400, body
    bad = {"code": "X", "name_en": "X", "width_mm": "80", "height_mm": "30", "layout": "SHEET", "columns": 3}
    assert client.post(TEMPLATES, bad | {"fields": ["name"]}, format="json").status_code == 400
    assert client.post(TEMPLATES, bad | {"columns": 2, "fields": ["password"]}, format="json").status_code == 400
    small = template(world, "SMALL")
    version = {"If-Match": f'"{small.version}"'}
    url = f"{TEMPLATES}{small.pk}/"
    assert client.patch(url, {"fields": ["password"]}, format="json", headers=version).status_code == 400
    assert client.post("/api/v1/labels/preview/", {"width_mm": "-1"}, format="json").status_code == 400


def test_templates_are_managed_organization_wide_with_if_match(two_orgs, world):
    client = two_orgs.a.client
    body = {"code": "MINE", "name_en": "Mine", "width_mm": "60", "height_mm": "40", "fields": ["name", "value"]}
    made = client.post(TEMPLATES, body, format="json")
    assert made.status_code == 201, made.content
    assert client.post(TEMPLATES, body, format="json").status_code == 409
    url = f"{TEMPLATES}{made.json()['id']}/"
    assert client.patch(url, {"width_mm": "55"}, format="json", headers={"If-Match": '"9"'}).status_code == 412
    changed = client.patch(url, {"width_mm": "55"}, format="json", headers={"If-Match": made["ETag"]})
    assert changed.status_code == 200 and changed.json()["width_mm"] == "55.00"
    narrow = limited(two_orgs, PRINT, MANAGE, warehouses=[world.warehouse.pk])
    refused = narrow.post(TEMPLATES, body | {"code": "OTHER"}, format="json")
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "scope_too_narrow"
    assert two_orgs.b.client.patch(url, {}, format="json", headers={"If-Match": '"2"'}).status_code == 404


def test_the_preview_saves_nothing_and_escapes_text(two_orgs, world):
    body = {"width_mm": "50", "height_mm": "25", "fields": ["name", "value"], "name_en": "<script>"}
    response = two_orgs.a.client.post("/api/v1/labels/preview/", body, format="json")
    assert response.status_code == 200, response.content
    assert "Sample item" in response.json()["html"] and "<script>" not in response.json()["html"]
    assert LabelTemplate.objects.for_org(world.org).count() == 3


def test_the_printer_is_chosen_by_setting(world, settings):
    settings.ADAPTERS = settings.ADAPTERS | {"label_printer": "mock"}
    MockLabelPrinter.clear()
    printing.print_labels(world.actor, world.org, template(world), [printing.Target("ITEM", world.item.pk)], "PDF")
    assert [(code, len(labels), fmt) for code, labels, fmt in MockLabelPrinter.printed] == [("LARGE", 1, "PDF")]
