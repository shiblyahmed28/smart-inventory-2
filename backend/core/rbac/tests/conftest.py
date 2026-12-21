import pytest

from core.rbac import services


@pytest.fixture(autouse=True)
def _synced(db):
    """The permission table mirrors the registry (what `sync_permissions` / `seed_demo` do)."""
    services.sync_permissions()
