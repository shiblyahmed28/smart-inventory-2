import time
import uuid

import pytest
from django.db import connection

from core.common.exceptions import PreconditionFailed
from core.common.tests.testapp.models import Widget
from core.organizations.tests.factories import make_org

pytestmark = pytest.mark.django_db


def make(name="w", **kw):
    return Widget.objects.create(name=name, organization=kw.pop("organization", None) or make_org("ORG-A"), **kw)


def test_pk_is_uuidv7_generated_by_postgres():
    w = make()
    assert isinstance(w.id, uuid.UUID)
    assert w.id.version == 7
    assert w.created_at is not None


def test_uuidv7_keys_sort_by_creation_time():
    ids = []
    for i in range(5):
        ids.append(make(f"w{i}").id)
        time.sleep(0.003)
    assert ids == sorted(ids)
    assert list(Widget.objects.order_by("id").values_list("id", flat=True)) == ids


def test_organization_filter():
    other = make_org("ORG-B")
    make("a")
    make("b", organization=other)
    assert [w.name for w in Widget.for_organization(other.pk)] == ["b"]
    assert [w.name for w in Widget.objects.for_org(other)] == ["b"]  # queryset method, instance or id
    assert [w.name for w in Widget.objects.for_org(other.pk)] == ["b"]


def test_soft_delete_round_trip(user_factory):
    w = make()
    actor = user_factory()
    w.deactivate(actor)
    w.refresh_from_db()
    assert (w.is_active, w.deactivated_by) == (False, actor) and w.deactivated_at
    w.reactivate()
    w.refresh_from_db()
    assert w.is_active and w.deactivated_at is None and w.deactivated_by is None
    assert Widget.objects.filter(pk=w.pk).exists()  # never deleted


def test_versioned_increments_and_if_match():
    w = make()
    assert w.etag == '"1"'
    w.check_if_match('"1"')
    w.name = "changed"
    w.save()
    w.refresh_from_db()
    assert w.version == 2
    with pytest.raises(PreconditionFailed):
        w.check_if_match('"1"')
    with pytest.raises(PreconditionFailed):
        w.check_if_match(None)
    w.check_if_match("2")


def test_updated_at_moves_on_save():
    w = make()
    first = w.updated_at
    w.name = "x"
    w.save()
    w.refresh_from_db()
    assert w.updated_at > first


def test_quantity_column_is_numeric_18_6():
    with connection.cursor() as cur:
        cur.execute(
            "SELECT numeric_precision, numeric_scale FROM information_schema.columns "
            "WHERE table_name='commontests_widget' AND column_name='qty'"
        )
        assert cur.fetchone() == (18, 6)
