"""Module flags: `require_module` makes a module's endpoints 404 while the module is off."""

from __future__ import annotations

import pytest
from django.urls import path
from rest_framework.response import Response
from rest_framework.views import APIView

from core.rbac.api.permissions import ANY_MEMBER, RequiresPermission
from core.settings_registry import registry, selectors
from core.settings_registry.api.permissions import require_module
from core.settings_registry.models import FeatureFlag
from core.settings_registry.registry import ModuleDef

registry.register_module(ModuleDef("dummy_module", "Dummy", "ডামি"))


class DummyView(APIView):
    permission_classes = [require_module("dummy_module"), RequiresPermission]
    required_permission = ANY_MEMBER

    def get(self, request):
        return Response({"ok": True})


urlpatterns = [path("dummy/", DummyView.as_view())]

pytestmark = [pytest.mark.django_db, pytest.mark.urls(__name__)]


@pytest.fixture(autouse=True)
def dummy_flag():
    registry.register_module(ModuleDef("dummy_module", "Dummy", "ডামি"))
    yield
    registry.unregister("dummy_module")


def test_a_disabled_module_is_404(two_orgs):
    assert two_orgs.a.client.get("/dummy/").status_code == 404


def test_turning_it_on_for_the_organization_opens_it_there_only(two_orgs):
    FeatureFlag.objects.create(key="dummy_module", organization=two_orgs.a.organization, enabled=True)
    assert two_orgs.a.client.get("/dummy/").status_code == 200
    assert two_orgs.b.client.get("/dummy/").status_code == 404


def test_the_organization_override_wins_over_the_system_flag(two_orgs):
    FeatureFlag.objects.create(key="dummy_module", enabled=True)
    FeatureFlag.objects.create(key="dummy_module", organization=two_orgs.a.organization, enabled=False)
    assert two_orgs.a.client.get("/dummy/").status_code == 404
    assert two_orgs.b.client.get("/dummy/").status_code == 200


def test_anonymous_is_401_whatever_the_flag(api_client):
    assert api_client.get("/dummy/").status_code == 401


def test_a_super_admin_gets_404_too(two_orgs):
    assert two_orgs.super_client(two_orgs.a.organization).get("/dummy/").status_code == 404


def test_source_levels(two_orgs):
    org = two_orgs.a.organization
    assert selectors.describe_module("dummy_module", org)["source"] == "DEFAULT"
    FeatureFlag.objects.create(key="dummy_module", enabled=True)
    assert selectors.describe_module("dummy_module", org)["source"] == "SYSTEM"
    FeatureFlag.objects.create(key="dummy_module", organization=org, enabled=False)
    assert selectors.describe_module("dummy_module", org)["source"] == "ORGANIZATION"
