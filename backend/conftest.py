"""Project-wide pytest plugins: fake JWKS, token and authenticated-client fixtures for every test."""

import pytest

from core.common import events

pytest_plugins = ["core.accounts.tests.fixtures", "core.organizations.tests.fixtures"]


@pytest.fixture(autouse=True)
def _keep_event_subscribers():
    """The apps subscribe once, when Django starts: a test that clears or adds subscribers must not leave the next one
    in the same worker without them."""
    kept = {name: list(handlers) for name, handlers in events._subscribers.items()}
    yield
    events._subscribers.clear()
    events._subscribers.update(kept)
