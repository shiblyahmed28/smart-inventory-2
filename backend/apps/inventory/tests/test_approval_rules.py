"""CR-105: resolvers added by another app, thresholds per step, the optional first step, the per-warehouse override,
the inbox across document types and the child-document split."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from apps.warehouses import services as wh
from apps.workflow import registry
from apps.workflow.services import engine, split
from core.common.exceptions import UnprocessableError, ValidationFailed
from core.organizations.tests.fixtures import grant
from core.settings_registry import services as settings_services

from .test_approval_api import APPROVALS, CHAINS, call, draft
from .test_approval_engine import Site

pytestmark = pytest.mark.django_db


@pytest.fixture
def site(two_orgs) -> Site:
    return Site(two_orgs)


def users(*people: Any) -> dict[str, Any]:
    return {"users": [p.pk for p in people]}


def approvers(instance: Any) -> list[list[str]]:
    return [step["approvers"] for step in instance.steps]


def limit(site: Site, maximum: int) -> None:
    w = site.world
    wh.create_item_policy(w.actor, w.warehouse, {"item": w.item.pk, "max_qty": maximum})


@pytest.fixture
def named_by_another_app(site):
    """What an edition would register in its `ready()`."""
    seen: list[registry.ResolveContext] = []

    def resolve(context: registry.ResolveContext) -> list[Any]:
        seen.append(context)
        return [site.three.pk]

    registry.register_resolver(registry.Resolver("test.zone_head", "Zone head", "জোন প্রধান", resolve))
    yield seen
    registry.unregister_resolver("test.zone_head")


def test_a_resolver_of_another_app_names_the_approvers(site, named_by_another_app):
    site.chain({"resolver": "test.zone_head"})
    transfer = site.transfer()
    instance = site.submit(transfer)
    assert approvers(instance) == [[str(site.three.pk)]]
    assert named_by_another_app[-1].document_id == transfer.pk
    assert site.act(site.three, instance).status == "APPROVED"


def test_whoever_a_resolver_names_still_needs_the_permission(site):
    outsider = site.person(site.other)
    registry.register_resolver(registry.Resolver("test.outsider", "Outsider", "বাইরের", lambda c: [outsider.pk]))
    try:
        site.chain({"resolver": "test.outsider"})
        with pytest.raises(UnprocessableError):
            site.submit(site.transfer())
    finally:
        registry.unregister_resolver("test.outsider")


def test_a_resolver_that_is_not_installed_is_refused(site):
    with pytest.raises(ValidationFailed):
        site.chain({"resolver": "nothing.here"})


@pytest.mark.parametrize(("qty", "steps"), [(10, 1), (60, 2)])
def test_a_quantity_threshold_selects_the_steps(site, qty, steps):
    limit(site, 100)
    site.chain(users(site.one), {**users(site.two), "min_qty_factor": Decimal("0.5")})
    assert len(site.submit(site.transfer(qty)).steps) == steps


def test_a_quantity_threshold_applies_when_the_item_has_no_limit(site):
    site.chain(users(site.one), {**users(site.two), "min_qty_factor": Decimal("0.5")})
    assert len(site.submit(site.transfer(1)).steps) == 2


def test_a_value_threshold_selects_the_steps(site):
    site.chain(users(site.one), {**users(site.two), "min_amount": Decimal(10**9)})
    assert approvers(site.submit(site.transfer())) == [[str(site.one.pk)]]


def test_a_chain_needs_one_step_that_always_applies(site):
    with pytest.raises(ValidationFailed):
        site.chain({**users(site.one), "min_amount": Decimal(1)}, {**users(site.two), "min_qty_factor": Decimal(1)})


def test_only_the_first_step_can_be_optional(site):
    with pytest.raises(ValidationFailed):
        site.chain(users(site.one), {**users(site.two), "optional": True})


@pytest.mark.parametrize(("on", "steps"), [(True, 2), (False, 1)])
def test_the_optional_first_step_follows_the_warehouses_setting(site, on, steps):
    w = site.world
    settings_services.set_value(
        w.actor, "workflow.transfer.optional_first_step", on, organization=w.org, warehouse_id=w.warehouse.pk
    )
    site.chain({**users(site.one), "optional": True}, users(site.two))
    instance = site.submit(site.transfer())
    assert len(instance.steps) == steps and [s["order"] for s in instance.steps] == list(range(1, steps + 1))
    assert approvers(instance)[-1] == [str(site.two.pk)]


def test_the_warehouses_own_chain_wins_over_the_general_one(site):
    site.chain(users(site.one), priority=50)
    own = site.chain(users(site.two), priority=10, conditions={"warehouse_ids": [str(site.world.warehouse.pk)]})
    assert site.submit(site.transfer()).workflow_id == own.pk


def test_the_inbox_holds_every_kind_of_document(site):
    both = site.person(codes=["inventory.transfer.approve", "inventory.adjustment.post"])
    site.set("inventory.adjustment_approval", True)
    site.chain(users(both))
    site.chain(users(both), document_type="adjustment")
    site.submit(site.transfer())
    w = site.world
    engine.start(w.actor, w.org, "adjustment", draft(site, 1).pk)
    rows = call(both, site, "get", f"{APPROVALS}inbox/").json()["results"]
    assert {x["document_type"] for x in rows} == {"transfer", "adjustment"}


def test_lines_needing_another_chain_go_to_a_child_document(site):
    w = site.world
    site.chain(users(site.one), priority=50)
    site.chain(users(site.two), priority=10, conditions={"category_ids": [str(w.other.category_id)]})
    w.receive(10, item=w.other)
    parent = site.transfer()
    made: list[list[int]] = []

    def info_of(lines: Any) -> registry.DocumentInfo:
        return registry.DocumentInfo(
            number="", title="", version=1, open_for_approval=True, warehouse_id=w.warehouse.pk,
            requester_id=site.writer.pk,
            category_ids=frozenset({w.other.category_id} if 2 in lines else ()),
        )  # fmt: skip

    def child(lines: Any) -> Any:
        made.append(list(lines))
        return site.transfer(1).pk

    children = split.spawn_children(site.writer, w.org, "transfer", [1, 2], info_of, child)
    assert made == [[2]] and len(children) == 1 and children[0].document_id != parent.pk


def test_the_resolver_list_is_for_those_who_design_chains(site, named_by_another_app):
    admin = site.two_orgs.new_user()
    grant(admin, site.world.org, ["workflow.approval.manage"])
    listed = call(admin, site, "get", f"{CHAINS}resolvers/")
    assert listed.json() == [{"code": "test.zone_head", "name_en": "Zone head", "name_bn": "জোন প্রধান"}]
    assert call(site.one, site, "get", f"{CHAINS}resolvers/").status_code == 403


def test_the_api_takes_and_returns_the_new_step_fields(site, named_by_another_app):
    admin = site.two_orgs.new_user()
    grant(admin, site.world.org, ["workflow.approval.manage"])
    step = {"resolver": "test.zone_head", "optional": True}
    steps = [step, {"permission_holders": True}, {"users": [str(site.one.pk)], "min_amount": "500"}]
    body = {"document_type": "transfer", "name_en": "Chain", "steps": steps}
    made = call(admin, site, "post", CHAINS, body)
    assert made.status_code == 201, made.content
    first, _, last = made.json()["steps"]
    assert first["resolver"] == "test.zone_head" and first["optional"] is True
    assert Decimal(last["min_amount"]) == 500 and last["min_qty_factor"] is None
    bad = {**body, "steps": [{"permission_holders": True, "min_qty_factor": "-1"}]}
    assert call(admin, site, "post", CHAINS, bad).status_code == 400
