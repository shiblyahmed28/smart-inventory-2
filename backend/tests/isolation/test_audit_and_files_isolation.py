"""Audit entries and attachments through the isolation rules (invariant 11)."""

import uuid

import pytest
from django.urls import reverse

from core.audit import services as audit
from core.files.models import Attachment
from tests.isolation.harness import assert_isolated

pytestmark = pytest.mark.django_db


def test_audit_entries_are_isolated(two_orgs):
    assert_isolated(
        two_orgs,
        make_object=lambda org: audit.record(None, "test.isolated", org, organization=org),
        detail_url=lambda obj: reverse("audit-log-detail", kwargs={"pk": obj.pk}),
        list_url=reverse("audit-log-list"),
    )


def test_attachments_are_isolated(two_orgs):
    def make(org):
        owner = two_orgs.a.user if org == two_orgs.a.organization else two_orgs.b.user
        return Attachment.objects.create(
            organization=org, owner_type="organizations.organization", owner_id=org.pk, file=uuid.uuid4().hex,
            original_name="x.pdf", content_type="application/pdf", size=1, sha256="0" * 64, uploaded_by=owner,
        )  # fmt: skip

    # no list_url: the list is per owner record; listing another organization's owner is covered in core/files/tests
    assert_isolated(
        two_orgs, make_object=make, detail_url=lambda obj: reverse("attachment-detail", kwargs={"pk": obj.pk})
    )
