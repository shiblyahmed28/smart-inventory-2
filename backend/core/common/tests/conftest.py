import pytest
from rest_framework.test import APIClient

from core.common import events


@pytest.fixture
def api() -> APIClient:
    return APIClient(raise_request_exception=False)


@pytest.fixture(autouse=True)
def _clean_events():
    yield
    events.clear_subscribers()


@pytest.fixture
def urls(settings):
    settings.ROOT_URLCONF = "core.common.tests.urls"
