"""Session tracking, the deny list and force logout, through the real authentication class."""

import time
import uuid
from datetime import timedelta
from unittest import mock

import pytest
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from core.accounts.adapters.keycloak_admin import HttpKeycloakAdmin, KeycloakAdminError
from core.accounts.tests import jwt_helpers
from core.accounts.tests.fixtures import register_in_keycloak
from core.audit.models import ApiSession, AuditLog
from core.organizations.tests.factories import make_member

pytestmark = pytest.mark.django_db

CODE = "users.session.force_logout"


@pytest.fixture(autouse=True)
def empty_cache():
    cache.clear()
    yield
    cache.clear()


def client_with(user, sid=None, *, issued_in=0, organization=None, **headers) -> APIClient:
    claims = {"iat": int(time.time()) + issued_in, **({"sid": sid} if sid else {})}
    token = jwt_helpers.make_token(user.keycloak_sub, username=user.username, email=user.email, claims=claims)
    client = APIClient(raise_request_exception=False)
    if organization is not None:
        headers["HTTP_X_ORGANIZATION_ID"] = str(organization.pk)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}", **headers)
    return client


@pytest.fixture
def person(two_orgs, user_factory):
    """An ordinary member of organization A with a (mock) Keycloak account."""
    user = register_in_keycloak(user_factory(username="karim"))
    make_member(user, two_orgs.a.organization, default=True)
    return user


def sign_in(user, **kwargs) -> tuple[str, APIClient]:
    sid = uuid.uuid4().hex
    client = client_with(user, sid, **kwargs)
    assert client.get("/api/v1/me/").status_code == 200
    return sid, client


# ---------------------------------------------------------------- tracking
def test_the_first_request_of_a_session_records_it(person):
    sid, _ = sign_in(person, HTTP_USER_AGENT="Probe/1.0", HTTP_X_FORWARDED_FOR="203.0.113.9")
    session = ApiSession.objects.get(keycloak_session_id=sid)
    assert (session.user_id, session.ip, session.user_agent, session.ended_at) == (
        person.pk, "203.0.113.9", "Probe/1.0", None,
    )  # fmt: skip


def test_last_seen_is_written_at_most_once_a_minute(person):
    sid, client = sign_in(person)
    first = ApiSession.objects.get(keycloak_session_id=sid).last_seen_at
    assert client.get("/api/v1/me/").status_code == 200
    assert ApiSession.objects.get(keycloak_session_id=sid).last_seen_at == first
    cache.delete(f"audit:seen_sid:{sid}")  # the minute is over
    assert client.get("/api/v1/me/").status_code == 200
    assert ApiSession.objects.get(keycloak_session_id=sid).last_seen_at > first


def test_a_token_without_a_session_id_is_accepted_and_not_tracked(person):
    assert client_with(person).get("/api/v1/me/").status_code == 200
    assert not ApiSession.objects.exists()


def test_an_ended_session_stays_refused_after_the_cache_is_lost(two_orgs, person):
    sid, client = sign_in(person)
    session = ApiSession.objects.get(keycloak_session_id=sid)
    assert two_orgs.a.client.post(f"/api/v1/sessions/{session.pk}/force-logout/").status_code == 204
    cache.clear()
    assert client.get("/api/v1/me/").status_code == 401
    assert client.get("/api/v1/me/").status_code == 401


# ---------------------------------------------------------------- one session
def test_a_force_logged_out_token_is_rejected_on_the_next_request(two_orgs, person, keycloak_mock):
    sid, client = sign_in(person)
    _, other = sign_in(person)
    session = ApiSession.objects.get(keycloak_session_id=sid)

    assert two_orgs.a.client.post(f"/api/v1/sessions/{session.pk}/force-logout/").status_code == 204

    refused = client.get("/api/v1/me/")
    assert refused.status_code == 401
    assert refused.json()["error"]["code"] == "not_authenticated"
    assert other.get("/api/v1/me/").status_code == 200  # only that one session
    assert ("logout_session", (sid,)) in keycloak_mock.calls
    session.refresh_from_db()
    assert session.end_reason == "FORCED" and session.ended_at is not None
    entry = AuditLog.objects.get(action="audit.session.force_logout")
    assert (entry.actor_id, entry.organization_id, entry.object_id) == (
        two_orgs.a.user.pk, two_orgs.a.organization.pk, session.pk,
    )  # fmt: skip


def test_when_keycloak_is_down_the_answer_is_503_and_the_token_is_dead_anyway(two_orgs, person, keycloak_mock):
    sid, client = sign_in(person)
    session = ApiSession.objects.get(keycloak_session_id=sid)
    url = f"/api/v1/sessions/{session.pk}/force-logout/"
    keycloak_mock.fail_next["logout_session"] = KeycloakAdminError("down")

    assert two_orgs.a.client.post(url).status_code == 503
    assert client.get("/api/v1/me/").status_code == 401
    assert two_orgs.a.client.post(url).status_code == 204  # and it can be repeated
    assert AuditLog.objects.filter(action="audit.session.force_logout").count() == 1


# ---------------------------------------------------------------- every session of a person
def test_logging_a_user_out_everywhere_kills_all_their_tokens(two_orgs, person, keycloak_mock):
    _, first = sign_in(person)
    _, second = sign_in(person)
    without_sid = client_with(person)

    assert two_orgs.a.client.post(f"/api/v1/users/{person.pk}/force-logout/").status_code == 204

    for client in (first, second, without_sid):
        assert client.get("/api/v1/me/").status_code == 401
    assert ("logout_user", (person.keycloak_sub,)) in keycloak_mock.calls
    assert not ApiSession.objects.filter(user=person, ended_at__isnull=True).exists()
    assert AuditLog.objects.get(action="audit.user.force_logout").changes == {"sessions_ended": 2}


def test_a_new_sign_in_after_a_force_logout_works(two_orgs, person):
    sign_in(person)
    assert two_orgs.a.client.post(f"/api/v1/users/{person.pk}/force-logout/").status_code == 204
    sign_in(person, issued_in=5)


def test_keycloak_sessions_the_api_never_saw_are_denied_too(two_orgs, person):
    assert two_orgs.a.client.post(f"/api/v1/users/{person.pk}/force-logout/").status_code == 204
    # the mock account had two sessions, s0 and s1, neither of which has called this API
    assert client_with(person, "s0", issued_in=5).get("/api/v1/me/").status_code == 401
    assert client_with(person, "s1", issued_in=5).get("/api/v1/me/").status_code == 401


def test_user_logout_with_keycloak_down_is_503_and_the_tokens_are_dead(two_orgs, person, keycloak_mock):
    _, client = sign_in(person)
    keycloak_mock.fail_next["logout_user"] = KeycloakAdminError("down")
    assert two_orgs.a.client.post(f"/api/v1/users/{person.pk}/force-logout/").status_code == 503
    assert client.get("/api/v1/me/").status_code == 401


# ---------------------------------------------------------------- who may
def test_no_permission_is_403(two_orgs, person):
    sid, _ = sign_in(person)
    session = ApiSession.objects.get(keycloak_session_id=sid)
    client = two_orgs.nobody(two_orgs.a.organization)
    assert client.get("/api/v1/sessions/").status_code == 403
    assert client.post(f"/api/v1/sessions/{session.pk}/force-logout/").status_code == 403
    assert client.post(f"/api/v1/users/{person.pk}/force-logout/").status_code == 403


def test_another_organization_is_404(two_orgs, person):
    sid, client = sign_in(person)
    session = ApiSession.objects.get(keycloak_session_id=sid)
    assert two_orgs.b.client.post(f"/api/v1/sessions/{session.pk}/force-logout/").status_code == 404
    assert two_orgs.b.client.post(f"/api/v1/users/{person.pk}/force-logout/").status_code == 404
    assert client.get("/api/v1/me/").status_code == 200


def test_outside_the_unit_scope_is_404(two_orgs, person):
    sid, client = sign_in(person)
    session = ApiSession.objects.get(keycloak_session_id=sid)
    scoped = two_orgs.with_permissions(two_orgs.a.organization, [CODE], scope="ORG_UNIT")  # reaches no unit
    assert scoped.get("/api/v1/sessions/").json()["results"] == []
    assert scoped.post(f"/api/v1/sessions/{session.pk}/force-logout/").status_code == 404
    assert scoped.post(f"/api/v1/users/{person.pk}/force-logout/").status_code == 404
    assert client.get("/api/v1/me/").status_code == 200


def test_invalid_input_is_400(two_orgs):
    assert two_orgs.a.client.get("/api/v1/sessions/?user=not-a-uuid").status_code == 400
    bad = two_orgs.a.client
    bad.credentials(HTTP_AUTHORIZATION=bad._credentials["HTTP_AUTHORIZATION"], HTTP_X_ORGANIZATION_ID="nope")
    assert bad.post(f"/api/v1/sessions/{uuid.uuid4()}/force-logout/").status_code == 400
    assert bad.post(f"/api/v1/users/{uuid.uuid4()}/force-logout/").status_code == 400


def test_an_admin_cannot_log_out_somebody_who_holds_more_than_they_do(two_orgs, person):
    from core.organizations.tests.fixtures import grant

    grant(person, two_orgs.a.organization, ["rbac.role.edit"])
    limited = two_orgs.with_permissions(two_orgs.a.organization, [CODE])
    assert limited.post(f"/api/v1/users/{person.pk}/force-logout/").status_code == 403


def test_a_person_shared_with_another_organization_is_for_the_super_admin(two_orgs, person):
    sid, _ = sign_in(person)
    session = ApiSession.objects.get(keycloak_session_id=sid)
    make_member(person, two_orgs.b.organization, default=False)
    a = two_orgs.a
    assert a.client.get("/api/v1/sessions/?user=" + str(person.pk)).json()["results"] == []
    assert a.client.post(f"/api/v1/sessions/{session.pk}/force-logout/").status_code == 404
    assert a.client.post(f"/api/v1/users/{person.pk}/force-logout/").status_code == 403
    root = two_orgs.super_client(a.organization)
    assert root.post(f"/api/v1/users/{person.pk}/force-logout/").status_code == 204


def test_only_a_super_admin_logs_out_a_super_admin(two_orgs, user_factory):
    boss = register_in_keycloak(user_factory(username="boss", is_super_admin=True))
    make_member(boss, two_orgs.a.organization, default=True)
    assert two_orgs.a.client.post(f"/api/v1/users/{boss.pk}/force-logout/").status_code == 403
    root = two_orgs.super_client(two_orgs.a.organization)
    assert root.post(f"/api/v1/users/{boss.pk}/force-logout/").status_code == 204


# ---------------------------------------------------------------- lists
def test_the_admin_list_shows_open_sessions_of_the_organization_only(two_orgs, person):
    sid, _ = sign_in(person)
    two_orgs.b.client.get("/api/v1/me/")
    body = two_orgs.a.client.get("/api/v1/sessions/").json()
    assert [row["username"] for row in body["results"]] == ["karim"]
    assert "keycloak_session_id" not in body["results"][0]
    ApiSession.objects.filter(keycloak_session_id=sid).update(ended_at="2026-12-01T00:00:00Z")
    assert two_orgs.a.client.get("/api/v1/sessions/").json()["results"] == []


def test_a_session_the_realm_let_time_out_is_not_listed_but_is_not_ended(two_orgs, person):
    sid, client = sign_in(person)
    old = timezone.now() - timedelta(seconds=settings.SESSION_IDLE_SECONDS + 60)
    ApiSession.objects.filter(keycloak_session_id=sid).update(last_seen_at=old)
    assert two_orgs.a.client.get("/api/v1/sessions/").json()["results"] == []
    assert client.get("/api/v1/me/sessions/").json()["results"] == []
    row = ApiSession.objects.get(keycloak_session_id=sid)
    assert row.ended_at is None  # hiding is not ending: a live session of ours must never be refused by a guess
    cache.delete(f"audit:seen_sid:{sid}")  # the next request after the throttle window
    assert client.get("/api/v1/me/").status_code == 200
    assert len(two_orgs.a.client.get("/api/v1/sessions/").json()["results"]) == 1


# ---------------------------------------------------------------- my sessions
def test_my_sessions_lists_only_my_own(two_orgs, person, user_factory):
    _, client = sign_in(person)
    stranger = user_factory()
    sign_in(stranger)
    rows = client.get("/api/v1/me/sessions/").json()["results"]
    assert [row["user"] for row in rows] == [str(person.pk)]


def test_i_can_end_one_of_my_sessions(person, keycloak_mock):
    sid, client = sign_in(person)
    _, keep = sign_in(person)
    session = ApiSession.objects.get(keycloak_session_id=sid)
    assert keep.post(f"/api/v1/me/sessions/{session.pk}/end/").status_code == 204
    assert client.get("/api/v1/me/").status_code == 401
    assert keep.get("/api/v1/me/").status_code == 200
    assert AuditLog.objects.filter(action="audit.session.ended", actor_id=person.pk).exists()


def test_i_cannot_end_somebody_elses_session(person, user_factory):
    sid, client = sign_in(person)
    session = ApiSession.objects.get(keycloak_session_id=sid)
    _, stranger = sign_in(user_factory())
    assert stranger.post(f"/api/v1/me/sessions/{session.pk}/end/").status_code == 404
    assert client.get("/api/v1/me/").status_code == 200


# ---------------------------------------------------------------- the real adapter's new method
def test_http_logout_session_treats_an_unknown_session_as_done():
    adapter = HttpKeycloakAdmin()
    with mock.patch.object(adapter, "_request", side_effect=KeycloakAdminError("gone", status=404)) as call:
        adapter.logout_session("a/b")
    call.assert_called_once_with("DELETE", "/sessions/a%2Fb")


def test_http_logout_session_raises_other_failures():
    adapter = HttpKeycloakAdmin()
    with (
        mock.patch.object(adapter, "_request", side_effect=KeycloakAdminError("boom", status=500)),
        pytest.raises(KeycloakAdminError),
    ):
        adapter.logout_session("s1")
