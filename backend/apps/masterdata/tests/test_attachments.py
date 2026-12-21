"""Items and suppliers carry attachments (3.4): the owner types are registered with their own view permission."""

from __future__ import annotations

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.masterdata import services as md
from core.files.adapters.storage import MockFileStorage
from core.organizations.services import create_org_unit
from core.organizations.tests.fixtures import client_for, grant

pytestmark = pytest.mark.django_db

PDF = b"%PDF-1.7\ndata sheet\n%%EOF"


@pytest.fixture(autouse=True)
def empty_storage():
    MockFileStorage.clear()
    yield
    MockFileStorage.clear()


def upload(client, owner_type, owner):
    body = {"owner_type": owner_type, "owner_id": str(owner.pk), "file": SimpleUploadedFile("sheet.pdf", PDF)}
    return client.post("/api/v1/attachments/", body, format="multipart")


@pytest.fixture
def supplier(actor, org):
    return md.create_supplier(actor, org, {"code": "S1", "name_en": "Padma"})


@pytest.mark.parametrize("kind", ["masterdata.item", "masterdata.supplier"])
def test_an_item_or_supplier_takes_an_attachment_and_lists_it(two_orgs, make_item, supplier, kind):
    owner = make_item() if kind == "masterdata.item" else supplier
    client = two_orgs.a.client
    created = upload(client, kind, owner)
    assert created.status_code == 201, created.content
    listed = client.get("/api/v1/attachments/", {"owner_type": kind, "owner_id": str(owner.pk)}).json()
    assert [row["original_name"] for row in listed["results"]] == ["sheet.pdf"]


@pytest.mark.parametrize("kind", ["masterdata.item", "masterdata.supplier"])
def test_another_organization_gets_404(two_orgs, make_item, supplier, kind):
    owner = make_item() if kind == "masterdata.item" else supplier
    assert upload(two_orgs.b.client, kind, owner).status_code == 404
    listed = two_orgs.b.client.get("/api/v1/attachments/", {"owner_type": kind, "owner_id": str(owner.pk)})
    assert listed.status_code == 404


def test_the_records_own_view_permission_is_needed(two_orgs, org, make_item, supplier):
    item = make_item()
    uploader = two_orgs.new_user()
    grant(uploader, org, ["files.attachment.view", "files.attachment.upload"])  # no masterdata permission
    client = client_for(uploader, org)
    assert upload(client, "masterdata.item", item).status_code == 404
    assert upload(client, "masterdata.supplier", supplier).status_code == 404
    reader = two_orgs.new_user()
    grant(reader, org, ["files.attachment.view", "files.attachment.upload", "masterdata.item.view"])
    assert upload(client_for(reader, org), "masterdata.item", item).status_code == 201
    assert upload(client_for(reader, org), "masterdata.supplier", supplier).status_code == 404  # needs supplier.view


def test_a_unit_scoped_member_cannot_reach_master_data_attachments(two_orgs, org, make_item):
    item = make_item()
    unit = create_org_unit(None, org, {"code": "ONE", "name_en": "One", "type": "DEPARTMENT", "parent": None})
    narrow = two_orgs.new_user()
    grant(
        narrow, org, ["files.attachment.view", "files.attachment.upload", "masterdata.item.view"], "ORG_UNIT",
        default_org_unit=unit.pk,
    )  # fmt: skip
    assert upload(client_for(narrow, org), "masterdata.item", item).status_code == 404
