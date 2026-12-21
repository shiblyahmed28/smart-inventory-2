"""Invariant 7: only `services/posting.py` writes movements and balances. import-linter keeps other apps away from the
ledger models; this reads the source for a write from anywhere else, inside the inventory app too."""

from __future__ import annotations

import ast
import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[3]
LEDGER = {"InventoryMovement", "InventoryBalance", "ItemValuation", "CostLayer", "CostLayerConsumption"}
RELATED = {"movements", "layers"}  # reverse accessors that reach the ledger
WRITES = {
    "create",
    "bulk_create",
    "update",
    "bulk_update",
    "delete",
    "save",
    "get_or_create",
    "update_or_create",
    "add",
}
WRITER = "apps/inventory/services/posting.py"
VALUATION = "apps/inventory/services/valuation.py"  # the valuation part of the one path: only posting imports it
SQL = re.compile(
    r"(insert\s+into|update|delete\s+from)\s+inventory_(inventorymovement|inventorybalance|itemvaluation|costlayer|costlayerconsumption)\b",
    re.IGNORECASE,
)


def writes_to_ledger(source: str) -> list[int]:
    """Line numbers that construct a ledger row, call a write on a ledger queryset, or write its table in SQL."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and SQL.search(node.value):
            found.append(node.lineno)
        if not isinstance(node, ast.Call):
            continue
        if isinstance(node.func, ast.Name) and node.func.id in LEDGER:
            found.append(node.lineno)
        if isinstance(node.func, ast.Attribute) and node.func.attr in WRITES:
            chain = node.func.value
            names = {n.id for n in ast.walk(chain) if isinstance(n, ast.Name)}
            attributes = {n.attr for n in ast.walk(chain) if isinstance(n, ast.Attribute)}
            if names & LEDGER or attributes & (LEDGER | RELATED):
                found.append(node.lineno)
    return found


def test_nothing_but_the_posting_service_writes_the_ledger():
    offenders = {}
    for root in ("apps", "core", "config"):
        for path in (BACKEND / root).rglob("*.py"):
            name = path.relative_to(BACKEND).as_posix()
            if "/tests/" in name or "/migrations/" in name or name in (WRITER, VALUATION):
                continue
            if lines := writes_to_ledger(path.read_text()):
                offenders[name] = lines
    assert offenders == {}


def test_the_check_sees_the_writes_it_is_meant_to_see():
    assert writes_to_ledger((BACKEND / WRITER).read_text())
    for source in (
        "InventoryMovement.objects.create(a=1)",
        "InventoryBalance(on_hand=1)",
        "InventoryBalance.objects.filter(pk=1).update(on_hand=2)",
        "models.InventoryBalance.objects.bulk_create(rows)",
        "txn.movements.create()",
        "cursor.execute('UPDATE inventory_inventorybalance SET on_hand = 1')",
    ):
        assert writes_to_ledger(source), source
    assert not writes_to_ledger("InventoryBalance.objects.filter(pk=1).exists()")


def test_only_the_posting_path_moves_a_unit():
    """A unit's official place follows the ledger: only `services/tracking.py`, called by posting, writes it."""
    official = re.compile(r"\bcurrent_(location|warehouse)(_id)?[\"']?\s*(=[^=]|:)")
    for path in (BACKEND / "apps" / "inventory" / "services").glob("*.py"):
        if path.name != "tracking.py":
            assert not official.search(path.read_text()), path.name
    for path in (BACKEND / "apps").rglob("*.py"):
        name = path.relative_to(BACKEND).as_posix()
        if re.search(r"(import|from) [.\w]*\btracking\b", path.read_text()) and "/tests/" not in name:
            assert name == WRITER


def test_posting_code_never_names_what_hardware_detected():
    for name in (WRITER, "apps/inventory/services/tracking.py"):
        source = (BACKEND / name).read_text()
        assert not re.search(r"last_detect(ed_\w+|ion_source)\s*[=:\"']|detection_confidence", source), name


def test_only_the_posting_service_uses_the_valuation_strategies():
    users = [
        path.relative_to(BACKEND).as_posix()
        for path in (BACKEND / "apps").rglob("*.py")
        if "/tests/" not in path.as_posix() and re.search(r"(from|import) [.\w]*\bvaluation import", path.read_text())
    ]
    assert [u for u in users if u != "apps/inventory/models/__init__.py"] == [WRITER]
