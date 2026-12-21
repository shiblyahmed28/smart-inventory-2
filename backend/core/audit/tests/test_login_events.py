"""Keycloak event sync: idempotent, parsed, linked to local users; adapter parsing; scheduled task."""

import uuid
from datetime import timedelta
from unittest import mock

import pytest
from django.conf import settings
from django.utils import timezone

from core.audit import geo, useragent
from core.audit.adapters.keycloak_events import (
    HttpKeycloakEvents,
    KeycloakEvent,
    MockKeycloakEvents,
    parse_event,
)
from core.audit.models import ApiSession, LoginEvent
from core.audit.services.login_events import sync
from core.audit.tasks import sync_login_events

pytestmark = pytest.mark.django_db

CHROME_LINUX = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"


@pytest.fixture(autouse=True)
def events():
    MockKeycloakEvents.clear()
    yield MockKeycloakEvents.events
    MockKeycloakEvents.clear()


def event(event_type="LOGIN", *, minutes_ago=1, **fields) -> KeycloakEvent:
    return KeycloakEvent(
        id=fields.pop("id", uuid.uuid4().hex),
        type=event_type,
        at=timezone.now() - timedelta(minutes=minutes_ago),
        **fields,
    )


def test_running_the_sync_twice_adds_no_duplicates(events):
    events += [event(), event("LOGIN_ERROR"), event("LOGOUT")]
    assert sync() == 3
    assert sync() == 0
    assert LoginEvent.objects.count() == 3


def test_the_same_event_delivered_twice_in_one_fetch_is_stored_once(events):
    twice = event()
    events += [twice, twice]
    assert sync() == 1


def test_a_later_run_adds_only_the_new_events(events):
    events += [event(minutes_ago=10)]
    sync()
    events += [event(minutes_ago=1)]
    assert sync() == 1
    assert LoginEvent.objects.count() == 2


def test_an_event_that_arrives_late_is_still_picked_up(events):
    events += [event(minutes_ago=2)]
    sync()
    events += [event(minutes_ago=9)]  # older than the newest stored event, inside the overlap
    assert sync() == 1


def test_fields_user_link_and_user_agent_parsing(events, user_factory):
    user = user_factory(keycloak_sub="kc-1")
    events += [
        event(
            id="e1",
            user_id="kc-1",
            username="karim",
            session_id="s1",
            ip_address="203.0.113.7",
            user_agent=CHROME_LINUX,
        )
    ]
    sync()
    row = LoginEvent.objects.get(keycloak_event_id="e1")
    assert (row.user_id, row.username_attempted, row.ip) == (user.pk, "karim", "203.0.113.7")
    assert (row.browser, row.os, row.device) == ("Chrome 139", "Linux", "desktop")
    assert (row.geo_country, row.geo_city) == (None, None)


def test_a_failed_sign_in_with_an_unknown_name_has_no_user(events):
    events += [event("LOGIN_ERROR", username="nobody", ip_address="not-an-ip")]
    sync()
    row = LoginEvent.objects.get()
    assert (row.user_id, row.username_attempted, row.ip) == (None, "nobody", None)


def test_a_missing_user_agent_is_filled_from_the_api_session(events, user_factory):
    user = user_factory(keycloak_sub="kc-1")
    events += [event(user_id="kc-1", session_id="s1")]
    sync()
    assert LoginEvent.objects.get().browser == ""
    now = timezone.now()
    ApiSession.objects.create(
        user=user, keycloak_session_id="s1", started_at=now, last_seen_at=now, user_agent=CHROME_LINUX
    )
    sync()
    assert LoginEvent.objects.get().browser == "Chrome 139"


def test_a_logout_event_ends_the_api_session(events, user_factory):
    now = timezone.now()
    ApiSession.objects.create(user=user_factory(), keycloak_session_id="s9", started_at=now, last_seen_at=now)
    events += [event("LOGOUT", session_id="s9")]
    sync()
    assert ApiSession.objects.get().end_reason == "LOGOUT"


def test_the_task_runs_the_sync(events):
    events += [event()]
    assert sync_login_events() == 1


def test_the_task_is_scheduled_every_five_minutes():
    entry = settings.CELERY_BEAT_SCHEDULE["sync-login-events"]
    assert entry["task"] == sync_login_events.name
    assert entry["schedule"].minute == set(range(0, 60, 5))


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (CHROME_LINUX, ("Chrome 139", "Linux", "desktop")),
        ("Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:141.0) Gecko/20100101 Firefox/141.0", ("Firefox 141", "Windows", "desktop")),  # noqa: E501
        ("Mozilla/5.0 (Windows NT 10.0) AppleWebKit/537.36 Chrome/139.0 Safari/537.36 Edg/139.0", ("Edge 139", "Windows", "desktop")),  # noqa: E501
        ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/18.1 Safari/605.1.15", ("Safari 18", "macOS", "desktop")),  # noqa: E501
        ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1", ("Safari 18", "iOS", "mobile")),  # noqa: E501
        ("Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 Chrome/139.0 Mobile Safari/537.36", ("Chrome 139", "Android", "mobile")),  # noqa: E501
        ("Mozilla/5.0 (Linux; Android 15; SM-X910) AppleWebKit/537.36 Chrome/139.0 Safari/537.36", ("Chrome 139", "Android", "tablet")),  # noqa: E501
        ("Googlebot/2.1 (+http://www.google.com/bot.html)", ("", "", "bot")),
        ("curl/8.5.0", ("", "", "")),
        ("", ("", "", "")),
    ],
)  # fmt: skip
def test_user_agent_parser(value, expected):
    info = useragent.parse(value)
    assert (info.browser, info.os, info.device) == expected


def test_geo_without_a_database_file_is_empty(settings, tmp_path):
    settings.GEOIP_DB_PATH = str(tmp_path / "absent.mmdb")
    with geo.lookups() as locate:
        assert locate("203.0.113.7") == (None, None)


def test_geo_with_an_unreadable_file_is_empty(settings, tmp_path):
    broken = tmp_path / "broken.mmdb"
    broken.write_bytes(b"not a database")
    settings.GEOIP_DB_PATH = str(broken)
    with geo.lookups() as locate:
        assert locate("203.0.113.7") == (None, None)


def test_geo_with_a_database_returns_country_and_city(settings, tmp_path):
    present = tmp_path / "city.mmdb"
    present.write_bytes(b"x")
    settings.GEOIP_DB_PATH = str(present)
    reader = mock.Mock()
    reader.get.return_value = {"country": {"names": {"en": "Bangladesh"}}, "city": {"names": {"en": "Dhaka"}}}
    with mock.patch("maxminddb.open_database", return_value=reader), geo.lookups() as locate:
        assert locate("203.0.113.7") == ("Bangladesh", "Dhaka")
    reader.close.assert_called_once()


def test_parse_event():
    parsed = parse_event(
        {
            "id": "abc",
            "time": 1_790_000_000_000,
            "type": "LOGIN",
            "userId": "u1",
            "sessionId": "s1",
            "ipAddress": "10.0.0.1",
            "details": {"username": "karim"},
        }
    )
    assert (parsed.id, parsed.user_id, parsed.session_id, parsed.username) == ("abc", "u1", "s1", "karim")


def test_parse_event_without_an_id_is_stable():
    raw = {"time": 1_790_000_000_000, "type": "LOGIN", "userId": "u1", "sessionId": "s1"}
    assert parse_event(raw).id == parse_event(dict(raw)).id


def test_http_adapter_pages_and_leaves_out_service_account_logins():
    adapter = HttpKeycloakEvents()
    adapter.PAGE_SIZE = 2
    millis = int(timezone.now().timestamp() * 1000)
    pages = [
        [{"id": "1", "time": millis, "type": "LOGIN"}, {"id": "2", "time": millis, "type": "CLIENT_LOGIN"}],
        [{"id": "3", "time": millis, "type": "LOGOUT"}],
    ]
    with mock.patch.object(adapter.admin, "_request", side_effect=[(200, page, {}) for page in pages]) as call:
        found = adapter.fetch(timezone.now() - timedelta(hours=1))
    assert [e.id for e in found] == ["1", "3"]
    assert [c.kwargs["query"]["first"] for c in call.call_args_list] == ["0", "2"]
