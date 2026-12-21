import json
import logging
from unittest import mock

import pytest
from django.test import Client

from core.common.api import health


def test_live_needs_nothing():
    res = Client().get("/api/health/live")
    assert res.status_code == 200 and res.json() == {"status": "ok"}


@pytest.mark.django_db
def test_ready_ok_with_db_redis_and_keycloak():
    with (
        mock.patch.object(health, "_check_redis", return_value=True),
        mock.patch.object(health, "_check_keycloak", return_value=True),
    ):
        res = Client().get("/api/health/ready")
    assert res.status_code == 200
    assert res.json()["checks"] == {"database": "ok", "redis": "ok", "keycloak": "ok"}


@pytest.mark.django_db
def test_ready_is_503_when_keycloak_is_down():
    with (
        mock.patch.object(health, "_check_redis", return_value=True),
        mock.patch.object(health, "_check_keycloak", return_value=False),
    ):
        res = Client().get("/api/health/ready")
    assert res.status_code == 503
    assert res.json()["checks"]["keycloak"] == "fail"


@pytest.mark.django_db
def test_ready_is_503_when_redis_is_down():
    with (
        mock.patch.object(health.redis.Redis, "from_url", side_effect=ConnectionError("down")),
        mock.patch.object(health, "_check_keycloak", return_value=True),
    ):
        res = Client().get("/api/health/ready")
    assert res.status_code == 503
    assert res.json()["checks"] == {"database": "ok", "redis": "fail", "keycloak": "ok"}


def test_ready_is_503_when_database_is_down():
    with (
        mock.patch.object(health, "_check_db", return_value=False),
        mock.patch.object(health, "_check_redis", return_value=True),
    ):
        res = Client().get("/api/health/ready")
    assert res.status_code == 503 and res.json()["checks"]["database"] == "fail"


def test_request_id_generated_and_echoed():
    generated = Client().get("/api/health/live")["X-Request-Id"]
    assert len(generated) >= 8
    echoed = Client().get("/api/health/live", headers={"X-Request-Id": "abc-12345678"})["X-Request-Id"]
    assert echoed == "abc-12345678"
    unsafe = Client().get("/api/health/live", headers={"X-Request-Id": "bad id\r\nx"})["X-Request-Id"]
    assert unsafe != "bad id\r\nx" and "\n" not in unsafe


def test_json_logging_includes_request_id(capsys):
    from core.common.context import request_id_var
    from core.common.logging import JsonFormatter, RequestIdFilter

    record = logging.LogRecord("t", logging.INFO, "f", 1, "hello %s", ("w",), None)
    token = request_id_var.set("rid-1")
    try:
        RequestIdFilter().filter(record)
        line = JsonFormatter().format(record)
    finally:
        request_id_var.reset(token)
    data = json.loads(line)
    assert data["message"] == "hello w" and data["request_id"] == "rid-1" and data["level"] == "INFO"


def test_docs_and_schema_available_in_dev():
    assert Client().get("/api/schema/").status_code == 200
    assert Client().get("/api/docs/").status_code == 200
