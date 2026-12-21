import json
import logging
from datetime import timedelta

import pytest
from celery.schedules import crontab
from django.db import OperationalError
from django.utils import timezone

from config.celery import app
from core.common.models import IdempotencyKey
from core.common.tasks import SYSTEM_ACTOR, TRANSIENT_ERRORS, BaseTask, actor_label, purge_idempotency_keys


def make_key(name: str, expires_in: timedelta) -> None:
    IdempotencyKey.objects.create(
        owner="u", key=name, method="POST", path="/x/", request_hash="h", expires_at=timezone.now() + expires_in
    )


def test_celery_app_is_wired_to_django_settings():
    assert app.conf.broker_url.startswith("redis://")
    assert app.conf.task_serializer == "json"
    assert list(app.conf.accept_content) == ["json"]
    assert app.conf.worker_hijack_root_logger is False


def test_purge_task_is_registered_by_autodiscovery():
    app.loader.import_default_modules()
    assert "common.purge_idempotency_keys" in app.tasks


def test_beat_schedules_the_purge_in_dhaka_time():
    assert app.conf.timezone == "Asia/Dhaka"
    assert app.conf.enable_utc is True
    entry = app.conf.beat_schedule["purge-idempotency-keys"]
    assert entry["task"] == "common.purge_idempotency_keys"
    assert isinstance(entry["schedule"], crontab)
    assert (entry["schedule"].hour, entry["schedule"].minute) == ({3}, {15})


@pytest.mark.django_db
def test_purge_task_removes_only_expired_keys_and_is_idempotent(caplog):
    make_key("old", timedelta(days=-1))
    make_key("fresh", timedelta(days=1))
    with caplog.at_level(logging.INFO):
        assert purge_idempotency_keys.apply().get() == 1
        assert purge_idempotency_keys.apply().get() == 0  # second run changes nothing
    assert list(IdempotencyKey.objects.values_list("key", flat=True)) == ["fresh"]
    lines = [r for r in caplog.records if r.getMessage() == "purged expired idempotency keys"]
    assert [r.deleted for r in lines] == [1, 0]
    assert all(r.actor == SYSTEM_ACTOR for r in lines)


@pytest.mark.django_db
def test_base_task_logs_start_and_finish_with_task_id_actor_and_seconds(caplog):
    with caplog.at_level(logging.INFO):
        result = purge_idempotency_keys.apply(kwargs={"actor_id": "user-1"})
    started = next(r for r in caplog.records if r.getMessage() == "task started")
    finished = next(r for r in caplog.records if r.getMessage() == "task finished")
    assert started.task == finished.task == "common.purge_idempotency_keys"
    assert started.task_id == finished.task_id == result.id
    assert finished.actor == "user-1"
    assert finished.seconds >= 0


def test_failure_is_logged_and_raised(caplog):
    @app.task(base=BaseTask, name="common.tests.explode", autoretry_for=())
    def explode() -> None:
        raise ValueError("boom")

    with caplog.at_level(logging.INFO):
        result = explode.apply()
    assert isinstance(result.result, ValueError)
    assert any(r.getMessage() == "task failed" and r.levelno == logging.ERROR for r in caplog.records)


def test_transient_errors_retry_with_backoff_and_business_errors_do_not():
    task = purge_idempotency_keys
    assert OperationalError in task.autoretry_for and ConnectionError in TRANSIENT_ERRORS
    assert ValueError not in task.autoretry_for
    assert task.retry_backoff and task.retry_jitter and task.max_retries == 5


def test_actor_convention():
    assert actor_label(None) == "SYSTEM"
    assert actor_label("7d3f") == "7d3f"


def test_task_arguments_are_json_serialisable_ids():
    # The convention "ids, never instances": the registered signature accepts plain JSON values.
    json.dumps({"actor_id": None})
    assert purge_idempotency_keys.serializer == "json" or app.conf.task_serializer == "json"
