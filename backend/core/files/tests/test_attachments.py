"""Attachments: sniffing, limits, scope through the owner record, and the signed download link."""

import hashlib
import io
import time
import uuid
import zipfile
from unittest import mock

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from core.accounts import services as accounts
from core.audit.models import AuditLog
from core.files import services, sniff
from core.files.adapters.storage import LocalFileStorage, MockFileStorage
from core.files.models import Attachment
from core.organizations import services as org_services
from core.organizations.tests.fixtures import client_for, grant
from core.settings_registry.services import set_value

pytestmark = pytest.mark.django_db

PDF = b"%PDF-1.7\nchallan 42\n%%EOF"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
VIEW, UPLOAD, EV = "files.attachment.view", "files.attachment.upload", "users.employee.view"


@pytest.fixture(autouse=True)
def empty_storage():
    MockFileStorage.clear()
    yield
    MockFileStorage.clear()


@pytest.fixture
def units(two_orgs):
    org = two_orgs.a.organization
    return (
        org_services.create_org_unit(None, org, {"code": "IN", "name_en": "Inside"}),
        org_services.create_org_unit(None, org, {"code": "OUT", "name_en": "Outside"}),
    )


@pytest.fixture
def employee(two_orgs, units):
    return accounts.create_employee(
        two_orgs.a.user, two_orgs.a.organization, {"employee_no": "E1", "name_en": "Rahim", "org_unit": units[0].pk}
    )


def scoped_client(organization, user_factory, codes, unit):
    """A member holding `codes` in the subtree of `unit`."""
    user = user_factory()
    grant(user, organization, codes, "ORG_UNIT", default_org_unit=unit.pk)
    return client_for(user, organization)


def post(client, owner, data=PDF, name="challan.pdf", owner_type="accounts.employee"):
    body = {"owner_type": owner_type, "owner_id": str(owner.pk), "file": SimpleUploadedFile(name, data)}
    return client.post("/api/v1/attachments/", body, format="multipart")


@pytest.fixture
def attached(two_orgs, employee) -> Attachment:
    response = post(two_orgs.a.client, employee)
    assert response.status_code == 201, response.content
    return Attachment.objects.get(pk=response.json()["id"])


def link_for(client, attachment) -> str:
    response = client.get(f"/api/v1/attachments/{attachment.pk}/download-url/")
    assert response.status_code == 200, response.content
    assert response.json()["expires_in"] == 300
    return response.json()["url"]


# ---------------------------------------------------------------- upload
def test_upload_stores_the_bytes_and_their_facts(two_orgs, employee, attached):
    assert attached.organization_id == two_orgs.a.organization.pk
    assert (attached.original_name, attached.content_type, attached.size) == (
        "challan.pdf",
        "application/pdf",
        len(PDF),
    )
    assert attached.sha256 == hashlib.sha256(PDF).hexdigest()
    assert MockFileStorage.files[attached.file] == PDF
    assert AuditLog.objects.filter(action="files.attachment.uploaded", object_id=attached.pk).exists()


def test_the_storage_key_is_never_returned(two_orgs, employee):
    assert "file" not in post(two_orgs.a.client, employee).json()


def test_the_type_comes_from_the_bytes_not_from_the_name(two_orgs, employee):
    assert post(two_orgs.a.client, employee, data=PNG, name="scan.pdf").json()["content_type"] == "image/png"


@pytest.mark.parametrize(
    ("data", "name", "code"),
    [
        (b"MZ\x90\x00\x03", "invoice.pdf", "type_not_allowed"),
        (b"<html><script>alert(1)</script></html>", "notes.txt", "type_not_allowed"),
        (b"#!/bin/sh\necho hi\n", "run.sh", "type_not_allowed"),
        (b"", "empty.pdf", "empty"),
    ],
    ids=["executable-named-pdf", "html-named-txt", "script", "empty"],
)
def test_refused_content_is_400_and_nothing_is_stored(two_orgs, employee, data, name, code):
    response = post(two_orgs.a.client, employee, data=data, name=name)
    assert response.status_code == 400
    assert response.json()["error"]["details"][0]["code"] == code
    assert not Attachment.objects.exists() and not MockFileStorage.files


def test_a_file_over_the_limit_is_400(two_orgs, employee):
    set_value(None, "files.max_upload_mb", 1, organization=two_orgs.a.organization)
    response = post(two_orgs.a.client, employee, data=PDF + b" " * (1024 * 1024))
    assert response.status_code == 400
    assert response.json()["error"]["details"][0]["code"] == "too_large"


def test_the_allowed_types_are_a_setting(two_orgs, employee):
    set_value(None, "files.allowed_types", ["image/png"], organization=two_orgs.a.organization)
    assert post(two_orgs.a.client, employee).status_code == 400


def test_missing_fields_are_400(two_orgs):
    assert two_orgs.a.client.post("/api/v1/attachments/", {}, format="multipart").status_code == 400


def test_the_stored_bytes_are_removed_when_the_row_cannot_be_written(two_orgs, employee):
    upload = SimpleUploadedFile("challan.pdf", PDF)
    with (
        mock.patch("core.audit.services.record", side_effect=RuntimeError("db gone")),
        pytest.raises(RuntimeError),
    ):
        services.upload(two_orgs.a.user, two_orgs.a.organization, "accounts.employee", employee.pk, upload)
    assert not MockFileStorage.files and not Attachment.objects.exists()


@pytest.mark.parametrize(
    ("given", "kept"),
    [("../../etc/passwd.txt", "passwd.txt"), ("C:\\docs\\list.txt", "list.txt"), ("a\u202etxt.txt", "atxt.txt")],
)
def test_file_names_are_cleaned(given, kept):
    assert services._clean_name(given) == kept


# ---------------------------------------------------------------- sniffing
def _zip(*names: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in names:
            archive.writestr(name, "x")
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("data", "name", "expected"),
    [
        (PDF, "a.pdf", "application/pdf"),
        (PNG, "a.png", "image/png"),
        (b"\xff\xd8\xff\xe0rest", "a.jpg", "image/jpeg"),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "a.webp", "image/webp"),
        (_zip("[Content_Types].xml", "word/document.xml"), "a.docx", sniff.DOCX),
        (_zip("[Content_Types].xml", "xl/workbook.xml"), "a.xlsx", sniff.XLSX),
        (_zip("[Content_Types].xml", "xl/workbook.xml", "xl/vbaProject.bin"), "a.xlsx", None),
        (_zip("payload.exe"), "a.docx", None),
        (b"PK\x03\x04broken", "a.docx", None),
        ("কোড,নাম\n1,কলম\n".encode(), "items.csv", "text/csv"),
        (b"plain note", "note.txt", "text/plain"),
        (b"plain note", "note.svg", None),
        (b"<svg onload=alert(1)>", "x.txt", None),
        (b"\xff\xfe\x00bad", "x.txt", None),
    ],
)
def test_sniffing(data, name, expected):
    assert sniff.content_type_of(data, name) == expected


# ---------------------------------------------------------------- reading
def test_list_and_detail(two_orgs, employee, attached):
    url = f"/api/v1/attachments/?owner_type=accounts.employee&owner_id={employee.pk}"
    assert [row["id"] for row in two_orgs.a.client.get(url).json()["results"]] == [str(attached.pk)]
    assert two_orgs.a.client.get(f"/api/v1/attachments/{attached.pk}/").status_code == 200


@pytest.mark.parametrize("query", ["", "?owner_type=accounts.employee", "?owner_type=accounts.employee&owner_id=nope"])
def test_list_needs_a_valid_owner(two_orgs, query):
    assert two_orgs.a.client.get(f"/api/v1/attachments/{query}").status_code == 400


def test_an_unknown_owner_type_is_404(two_orgs, employee):
    assert post(two_orgs.a.client, employee, owner_type="inventory.unicorn").status_code == 404


def test_an_owner_that_does_not_exist_is_404(two_orgs):
    url = f"/api/v1/attachments/?owner_type=accounts.employee&owner_id={uuid.uuid4()}"
    assert two_orgs.a.client.get(url).status_code == 404


def test_the_organization_itself_and_a_unit_can_own_files(two_orgs, units):
    org = two_orgs.a.organization
    assert (
        post(two_orgs.a.client, org, data=PNG, name="logo.png", owner_type="organizations.organization").status_code
        == 201
    )
    assert post(two_orgs.a.client, units[0], owner_type="organizations.orgunit").status_code == 201


def test_a_deactivated_attachment_is_gone(two_orgs, attached):
    attached.deactivate()
    assert two_orgs.a.client.get(f"/api/v1/attachments/{attached.pk}/").status_code == 404


# ---------------------------------------------------------------- who may
def test_no_permission_is_403(two_orgs, employee, attached):
    client = two_orgs.nobody(two_orgs.a.organization)
    assert client.get(f"/api/v1/attachments/?owner_type=accounts.employee&owner_id={employee.pk}").status_code == 403
    assert client.get(f"/api/v1/attachments/{attached.pk}/").status_code == 403
    assert client.get(f"/api/v1/attachments/{attached.pk}/download-url/").status_code == 403
    assert post(client, employee).status_code == 403


def test_viewing_does_not_allow_uploading(two_orgs, employee):
    assert post(two_orgs.with_permissions(two_orgs.a.organization, [VIEW, EV]), employee).status_code == 403


def test_a_user_of_another_organization_gets_404(two_orgs, employee, attached):
    other = two_orgs.b.client
    assert other.get(f"/api/v1/attachments/{attached.pk}/").status_code == 404
    assert other.get(f"/api/v1/attachments/{attached.pk}/download-url/").status_code == 404
    assert other.get(f"/api/v1/attachments/?owner_type=accounts.employee&owner_id={employee.pk}").status_code == 404
    assert post(other, employee).status_code == 404


def test_an_owner_outside_the_unit_scope_is_404(two_orgs, units, employee, attached, user_factory):
    client = scoped_client(two_orgs.a.organization, user_factory, [VIEW, UPLOAD, EV], units[1])
    assert client.get(f"/api/v1/attachments/{attached.pk}/").status_code == 404
    assert client.get(f"/api/v1/attachments/{attached.pk}/download-url/").status_code == 404
    assert post(client, employee).status_code == 404


def test_an_owner_inside_the_unit_scope_is_reachable(two_orgs, units, employee, attached, user_factory):
    client = scoped_client(two_orgs.a.organization, user_factory, [VIEW, UPLOAD, EV], units[0])
    assert client.get(f"/api/v1/attachments/{attached.pk}/").status_code == 200
    assert post(client, employee).status_code == 201


def test_organization_level_files_need_an_organization_wide_scope(two_orgs, units, user_factory):
    client = scoped_client(two_orgs.a.organization, user_factory, [VIEW, UPLOAD], units[0])
    assert post(client, two_orgs.a.organization, owner_type="organizations.organization").status_code == 404


def test_the_owners_own_view_permission_is_required(two_orgs, employee, attached):
    client = two_orgs.with_permissions(two_orgs.a.organization, [VIEW, UPLOAD])  # no users.employee.view
    assert client.get(f"/api/v1/attachments/{attached.pk}/").status_code == 404
    assert post(client, employee).status_code == 404


# ---------------------------------------------------------------- the signed link
def test_the_link_serves_the_file_without_a_token_header(two_orgs, attached, api_client):
    response = api_client.get(link_for(two_orgs.a.client, attached))
    assert response.status_code == 200
    assert b"".join(response.streaming_content) == PDF
    assert response["Content-Disposition"] == 'attachment; filename="challan.pdf"'
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["Content-Type"] == "application/pdf"
    assert AuditLog.objects.filter(action="files.attachment.download_link_issued", object_id=attached.pk).exists()


def test_the_link_expires_after_five_minutes(two_orgs, attached, api_client):
    url = link_for(two_orgs.a.client, attached)
    issued = time.time()
    with mock.patch("django.core.signing.time.time", return_value=issued + 299):
        assert api_client.get(url).status_code == 200
    with mock.patch("django.core.signing.time.time", return_value=issued + 302):
        response = api_client.get(url)
    assert response.status_code == 404


@pytest.mark.parametrize("token", ["nonsense", "a:b:c", "0b9d2f3e-5c1a-4e0b-9a77-3f1d2c4b5a69"])
def test_a_made_up_token_is_404(api_client, attached, token):
    assert api_client.get(f"/api/files/download/{token}/").status_code == 404


def test_a_tampered_link_is_404(two_orgs, attached, api_client):
    url = link_for(two_orgs.a.client, attached).rstrip("/")
    assert api_client.get(url[:-4] + ("AAAA" if not url.endswith("AAAA") else "BBBB") + "/").status_code == 404


def test_a_token_signed_for_another_purpose_is_404(two_orgs, attached, api_client):
    from django.core import signing

    token = signing.dumps({"a": str(attached.pk), "u": str(two_orgs.a.user.pk)}, salt="something.else")
    assert api_client.get(f"/api/files/download/{token}/").status_code == 404


def test_the_link_dies_with_the_issuers_account(two_orgs, attached, api_client):
    url = link_for(two_orgs.a.client, attached)
    two_orgs.a.user.is_active = False
    two_orgs.a.user.save()
    assert api_client.get(url).status_code == 404


def test_the_link_dies_with_the_issuers_access(two_orgs, attached, api_client):
    from core.organizations.models import OrganizationMembership
    from core.rbac.selectors import bump_rbac_version

    url = link_for(two_orgs.a.client, attached)
    OrganizationMembership.objects.filter(user=two_orgs.a.user).update(is_active=False)
    bump_rbac_version(two_orgs.a.organization)
    assert api_client.get(url).status_code == 404


def test_the_link_dies_with_the_attachment(two_orgs, attached, api_client):
    url = link_for(two_orgs.a.client, attached)
    attached.deactivate()
    assert api_client.get(url).status_code == 404


def test_a_missing_file_on_disk_is_404(two_orgs, attached, api_client):
    url = link_for(two_orgs.a.client, attached)
    MockFileStorage.clear()
    assert api_client.get(url).status_code == 404


# ---------------------------------------------------------------- local storage
def test_local_storage_round_trip(settings, tmp_path):
    settings.ATTACHMENTS_ROOT = str(tmp_path)
    storage = LocalFileStorage()
    storage.save("org/2026/12/abc", PDF)
    with storage.open("org/2026/12/abc") as handle:
        assert handle.read() == PDF
    with pytest.raises(FileExistsError):
        storage.save("org/2026/12/abc", b"other")
    storage.delete("org/2026/12/abc")
    with pytest.raises(FileNotFoundError):
        storage.open("org/2026/12/abc")


def test_local_storage_refuses_a_key_that_escapes_its_directory(settings, tmp_path):
    settings.ATTACHMENTS_ROOT = str(tmp_path / "root")
    with pytest.raises(ValueError, match="escapes"):
        LocalFileStorage().save("../outside", PDF)


class TestOrganizationLogo:
    URL = "/api/v1/organization-logo/"
    OWNER = "organizations.organization"

    def image(self, side, data=PNG, name="logo.png"):
        response = post(side.client, side.organization, data, name, owner_type=self.OWNER)
        assert response.status_code == 201, response.content
        return response.json()["id"]

    def choose(self, client, attachment_id):
        return client.put(self.URL, {"attachment": attachment_id}, format="json")

    def test_no_logo_is_204(self, two_orgs):
        assert two_orgs.a.client.get(self.URL).status_code == 204

    def test_a_chosen_image_is_served_to_every_member(self, two_orgs, user_factory):
        assert self.choose(two_orgs.a.client, self.image(two_orgs.a)).status_code == 204
        member = user_factory()
        grant(member, two_orgs.a.organization, [], "ORGANIZATION")
        response = client_for(member, two_orgs.a.organization).get(self.URL)
        assert response.status_code == 200
        assert response["Content-Type"] == "image/png"
        assert response["X-Content-Type-Options"] == "nosniff"
        assert b"".join(response.streaming_content) == PNG  # type: ignore[attr-defined]

    def test_the_change_is_audited(self, two_orgs):
        attachment_id = self.image(two_orgs.a)
        self.choose(two_orgs.a.client, attachment_id)
        entry = AuditLog.objects.filter(action__endswith="organization.updated").latest("at")
        assert entry.changes["after"]["logo_path"] == attachment_id

    def test_removing_it(self, two_orgs):
        self.choose(two_orgs.a.client, self.image(two_orgs.a))
        assert two_orgs.a.client.delete(self.URL).status_code == 204
        assert two_orgs.a.client.get(self.URL).status_code == 204

    def test_a_pdf_is_not_a_logo(self, two_orgs):
        attachment_id = self.image(two_orgs.a, PDF, "challan.pdf")
        response = self.choose(two_orgs.a.client, attachment_id)
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["code"] == "not_an_image"

    def test_a_file_of_another_record_is_404(self, two_orgs, employee):
        other = post(two_orgs.a.client, employee, PNG, "face.png").json()["id"]
        assert self.choose(two_orgs.a.client, other).status_code == 404

    def test_another_organizations_image_is_404(self, two_orgs):
        assert self.choose(two_orgs.a.client, self.image(two_orgs.b)).status_code == 404

    def test_a_path_pointing_outside_the_organization_serves_nothing(self, two_orgs):
        organization = two_orgs.a.organization
        organization.logo_path = self.image(two_orgs.b)
        organization.save(update_fields=["logo_path"])
        assert two_orgs.a.client.get(self.URL).status_code == 204

    def test_invalid_input_is_400(self, two_orgs):
        assert self.choose(two_orgs.a.client, "not-a-uuid").status_code == 400

    def test_no_permission_is_403(self, two_orgs):
        client = two_orgs.nobody(two_orgs.a.organization)
        assert self.choose(client, str(uuid.uuid4())).status_code == 403
        assert client.delete(self.URL).status_code == 403

    def test_a_unit_scoped_manager_is_403(self, two_orgs, units, user_factory):
        client = scoped_client(two_orgs.a.organization, user_factory, ["orgs.organization.manage"], units[0])
        assert client.delete(self.URL).status_code == 403
