import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("urls")]

KEYS = {"code", "message", "message_en", "message_bn", "details", "request_id"}


@pytest.mark.parametrize(
    ("kind", "status", "code"),
    [
        ("validation", 400, "validation_error"),
        ("not-found", 404, "not_found"),
        ("conflict", 409, "conflict"),
        ("invalid-state", 409, "invalid_state"),
        ("stock", 422, "insufficient_stock"),
        ("precondition", 412, "precondition_failed"),
        ("crash", 500, "server_error"),
    ],
)
def test_envelope(api, settings, kind, status, code):
    assert settings.DEBUG is False
    res = api.get(f"/boom/{kind}/")
    assert res.status_code == status
    err = res.json()["error"]
    assert set(err) == KEYS
    assert err["code"] == code
    assert err["message_en"] and err["message_bn"]
    assert err["request_id"] == res["X-Request-Id"]


def test_validation_details_name_the_field(api):
    err = api.get("/boom/validation/").json()["error"]
    fields = {d["field"] for d in err["details"]}
    assert "name" in fields and "lines[0]" in fields
    assert {"field", "code", "message"} <= set(err["details"][0])


def test_500_does_not_leak_internals(api):
    body = api.get("/boom/crash/").content.decode()
    assert "secret internal detail" not in body and "Traceback" not in body


def test_message_follows_accept_language(api):
    en = api.get("/boom/stock/", headers={"Accept-Language": "en"}).json()["error"]
    bn = api.get("/boom/stock/", headers={"Accept-Language": "bn"}).json()["error"]
    assert en["message"] == "Only 4.000000 PCS available."
    assert bn["message"] == "মাত্র ৪ পিস আছে।" == bn["message_bn"]
    assert bn["message_en"] == en["message_en"]


def test_default_permission_is_deny_all(api):
    res = api.get("/denied/")
    assert res.status_code == 401  # anonymous: the project authentication class (Keycloak JWT) asks for credentials
    assert res.json()["error"]["code"] == "not_authenticated"


def test_unknown_url_is_json_404(api):
    res = api.get("/no/such/path/")
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "not_found"
