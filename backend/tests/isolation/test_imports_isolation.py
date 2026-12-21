"""Import jobs through the isolation rules (invariant 11): another organization's job is 404 and never listed."""

import pytest
from django.urls import reverse

from apps.imports import services
from tests.isolation.harness import assert_isolated

pytestmark = pytest.mark.django_db


def test_import_jobs_are_isolated(two_orgs):
    def make(org):
        owner = two_orgs.a.user if org == two_orgs.a.organization else two_orgs.b.user
        from apps.imports import workbook
        from apps.imports.entities import ENTITIES

        columns = ENTITIES["UOM"].columns(org)
        content = workbook.build_export(
            columns, [{"code": "PCS", "name_en": "Piece", "uom_class": "COUNT", "decimals_allowed": "no"}]
        )
        return services.create_job(owner, org, "UOM", "ALL_OR_NOTHING", "u.xlsx", content)

    assert_isolated(
        two_orgs,
        make_object=make,
        detail_url=lambda obj: reverse("import-job-detail", kwargs={"pk": obj.pk}),
        list_url=reverse("import-job-list"),
    )
