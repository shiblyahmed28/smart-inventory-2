import uuid
from datetime import timedelta

import pytest
from django.utils import timezone

from core.common.idempotency import purge_expired
from core.common.models import IdempotencyKey
from core.common.tests import urls as test_urls

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("urls")]


@pytest.fixture(autouse=True)
def _reset_calls():
    test_urls.CALLS.clear()


def post(api, key, body, path="/create/"):
    headers = {"Idempotency-Key": key} if key else {}
    return api.post(path, body, format="json", headers=headers)


def test_replay_returns_identical_status_and_body_without_rerunning(api):
    key = str(uuid.uuid4())
    first = post(api, key, {"a": 1})
    second = post(api, key, {"a": 1})
    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    assert len(test_urls.CALLS) == 1
    assert second["Idempotent-Replayed"] == "true" and "Idempotent-Replayed" not in first


def test_same_key_different_body_is_409(api):
    key = str(uuid.uuid4())
    post(api, key, {"a": 1})
    res = post(api, key, {"a": 2})
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "idempotency_conflict"
    assert len(test_urls.CALLS) == 1


def test_same_key_other_path_is_409(api):
    key = str(uuid.uuid4())
    post(api, key, {})
    res = post(api, key, {}, path="/create-other/")
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "idempotency_conflict"
    assert len(test_urls.CALLS) == 1


def test_missing_or_bad_key_is_400(api):
    for key in (None, "not-a-uuid"):
        res = post(api, key, {"a": 1})
        assert res.status_code == 400
        assert res.json()["error"]["code"] == "idempotency_key_required"
    assert test_urls.CALLS == []


def test_expired_key_is_usable_again(api):
    key = str(uuid.uuid4())
    post(api, key, {"a": 1})
    IdempotencyKey.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    res = post(api, key, {"a": 2})  # different body is fine now: the old key expired
    assert res.status_code == 201
    assert len(test_urls.CALLS) == 2


def test_key_expires_after_seven_days(api):
    post(api, str(uuid.uuid4()), {})
    row = IdempotencyKey.objects.get()
    assert timedelta(days=6, hours=23) < row.expires_at - row.created_at <= timedelta(days=7, minutes=1)


def test_failed_request_releases_the_key(api):
    key = str(uuid.uuid4())
    res = post(api, key, {"fail": True})
    assert res.status_code == 422
    assert not IdempotencyKey.objects.exists()
    assert post(api, key, {"fail": True}).status_code == 422  # retried, not replayed
    assert len(test_urls.CALLS) == 2


def test_request_still_processing_is_409(api):
    key = str(uuid.uuid4())
    body = {"a": 1}
    post(api, key, body)
    IdempotencyKey.objects.update(response_status=None, response_body=None)  # simulate in flight
    res = post(api, key, body)
    assert res.status_code == 409 and res.json()["error"]["code"] == "conflict"


def test_purge_expired(api):
    post(api, str(uuid.uuid4()), {})
    post(api, str(uuid.uuid4()), {"b": 1})
    IdempotencyKey.objects.filter(pk=IdempotencyKey.objects.earliest("created_at").pk).update(
        expires_at=timezone.now() - timedelta(days=1)
    )
    assert purge_expired() == 1
    assert IdempotencyKey.objects.count() == 1


def test_stale_unfinished_claim_is_taken_over(api, settings):
    """A worker killed mid-request leaves a claim without a response; after the stale window the retry runs."""
    key = str(uuid.uuid4())
    post(api, key, {"a": 1})
    IdempotencyKey.objects.update(
        response_status=None, response_body=None, created_at=timezone.now() - settings.IDEMPOTENCY_STALE_AFTER * 2
    )
    res = post(api, key, {"a": 1})
    assert res.status_code == 201
    assert len(test_urls.CALLS) == 2
    assert IdempotencyKey.objects.get().response_status == 201
    assert post(api, key, {"a": 1})["Idempotent-Replayed"] == "true"  # and now it replays


def test_fresh_unfinished_claim_is_not_taken_over(api):
    key = str(uuid.uuid4())
    post(api, key, {"a": 1})
    IdempotencyKey.objects.update(response_status=None, response_body=None)
    assert post(api, key, {"a": 1}).status_code == 409
    assert len(test_urls.CALLS) == 1


def test_body_hash_ignores_key_order_and_whitespace(api):
    key = str(uuid.uuid4())
    first = api.post("/create/", '{"a": 1, "b": 2}', content_type="application/json", headers={"Idempotency-Key": key})
    second = api.post("/create/", '{"b":2,"a":1}', content_type="application/json", headers={"Idempotency-Key": key})
    assert first.status_code == 201 and second.status_code == 201
    assert second["Idempotent-Replayed"] == "true"


@pytest.mark.django_db(transaction=True)
def test_two_simultaneous_requests_with_one_key_run_the_view_once(urls):
    import threading

    from django.db import connection
    from rest_framework.test import APIClient

    key = str(uuid.uuid4())
    barrier = threading.Barrier(2)
    codes: list[int] = []

    def go() -> None:
        client = APIClient(raise_request_exception=False)
        barrier.wait()
        codes.append(client.post("/create/", {"a": 1}, format="json", headers={"Idempotency-Key": key}).status_code)
        connection.close()

    threads = [threading.Thread(target=go) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(test_urls.CALLS) == 1
    assert sorted(codes)[0] == 201 and sorted(codes)[1] in (201, 409)


def test_same_key_for_another_organization_is_a_conflict_not_a_replay(api):
    key = str(uuid.uuid4())
    headers = {"Idempotency-Key": key}
    first = api.post("/create/", {"a": 1}, format="json", headers={**headers, "X-Organization-Id": str(uuid.uuid4())})
    other = api.post("/create/", {"a": 1}, format="json", headers={**headers, "X-Organization-Id": str(uuid.uuid4())})
    assert first.status_code == 201 and other.status_code == 409
    assert other.json()["error"]["code"] == "idempotency_conflict"
    assert len(test_urls.CALLS) == 1
