"""Organization-isolation harness (AGENTS.md invariant 11: a cross-organization read is a critical bug).

Every later sub-phase that adds an organization-owned endpoint calls `assert_isolated` for it::

    def test_items_are_isolated(two_orgs):
        assert_isolated(
            two_orgs,
            detail_url=lambda obj: reverse("item-detail", kwargs={"pk": obj.pk}),
            list_url=reverse("item-list"),
            make_object=lambda organization: make_item(organization),
        )

What it proves, with an object that belongs to organization B:
1. a member of B can read it (control: the test is not vacuous);
2. a member of A, acting in A, gets 404 for it (and it is absent from A's list);
3. a member of A naming B in `X-Organization-Id` gets 403 on both the detail and the list;
4. a request with a malformed organization header is a 400, not a leak.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from core.organizations.tests.fixtures import TwoOrgs, client_for


def _ids(response: Any) -> set[str]:
    body = response.json()
    rows = body["results"] if isinstance(body, dict) and "results" in body else body
    return {str(row["id"]) for row in rows}


def assert_isolated(
    two_orgs: TwoOrgs,
    *,
    make_object: Callable[[Any], Any],
    detail_url: Callable[[Any], str],
    list_url: str | None = None,
    write_headers: Callable[[], dict[str, str]] | None = None,
) -> None:
    obj = make_object(two_orgs.b.organization)
    own = make_object(two_orgs.a.organization)  # an object of A, so A's list is not empty
    url = detail_url(obj)

    # 1. control: the owner sees it
    assert two_orgs.b.client.get(url).status_code == 200, "the owning organization must be able to read its object"

    # 2. another organization's object is a 404 (its existence is not revealed)
    assert two_orgs.a.client.get(url).status_code == 404, "another organization's object must be 404"
    for method in ("patch", "delete"):
        # an endpoint that demands an Idempotency-Key gets one, so the lookup itself is what answers
        headers = write_headers() if write_headers else {}
        assert getattr(two_orgs.a.client, method)(url, headers=headers).status_code in (403, 404, 405), method

    # 3. naming an organization the caller is not a member of is 403
    outsider = client_for(two_orgs.a.user, two_orgs.b.organization)
    assert outsider.get(url).status_code == 403
    if list_url:
        assert outsider.get(list_url).status_code == 403
        listed = _ids(two_orgs.a.client.get(list_url))
        assert str(obj.pk) not in listed, "another organization's object leaked into the list"
        assert str(own.pk) in listed, "the caller's own object should be listed"
        assert str(obj.pk) in _ids(two_orgs.b.client.get(list_url))

    # 4. a malformed header is rejected, never ignored
    assert client_for(two_orgs.a.user, "not-a-uuid").get(url).status_code == 400
