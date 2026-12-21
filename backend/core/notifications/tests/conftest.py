import pytest

from core.notifications import handlers
from core.notifications.adapters.email import MockEmailAdapter


@pytest.fixture(autouse=True)
def clean_outbox():
    handlers.connect()  # tests elsewhere may have cleared the event bus
    MockEmailAdapter.clear()
    yield
    MockEmailAdapter.clear()


@pytest.fixture
def outbox():
    return MockEmailAdapter.outbox
