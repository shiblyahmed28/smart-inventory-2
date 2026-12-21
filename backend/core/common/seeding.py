"""Framework for `python manage.py seed_demo` (D-011, AGENTS.md: demo data lives only in seeders).

Each app that has demo data adds a ``seed.py`` module and registers one seeder in it::

    from core.common.seeding import SeedContext, SeedResult, seeder

    @seeder("masterdata", order=30)
    def seed_masterdata(ctx: SeedContext) -> SeedResult: ...

Rules for a seeder: **idempotent** (running it twice changes nothing the second time; look rows up by a natural key and
update or skip), **profile-aware** (`ctx.profile` is ``demo``, ``test`` or ``large``) and **posts stock only through the
posting service** (invariant 7). `order` decides the sequence (lower first: identity, then masters, then stock);
`story` seeders build the client demonstration (history, a large catalogue, snapshots) and run only with an explicit
`--profile demo` (D-079). `reset` (optional) removes what the seeder created, and runs in reverse order. An
`on_request` seeder runs only when `--only` names it (posted stock cannot be removed again, so it is not part of the
default demo).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from importlib import import_module

from django.apps import apps
from django.utils import timezone

PROFILES = ("demo", "test", "large")


@dataclass(frozen=True)
class SeedContext:
    profile: str


@dataclass(frozen=True)
class SeedResult:
    created: int = 0
    existing: int = 0


SeedFunc = Callable[[SeedContext], SeedResult]
ResetFunc = Callable[[SeedContext], int]


@dataclass(frozen=True)
class Seeder:
    name: str
    order: int
    run: SeedFunc
    reset: ResetFunc | None = None
    on_request: bool = False
    story: bool = False


_registry: dict[str, Seeder] = {}


def seeder(
    name: str,
    *,
    order: int = 100,
    reset: ResetFunc | None = None,
    on_request: bool = False,
    story: bool = False,
) -> Callable[[SeedFunc], SeedFunc]:
    def register(func: SeedFunc) -> SeedFunc:
        _registry[name] = Seeder(name, order, func, reset, on_request, story)
        return func

    return register


def discover() -> None:
    """Import `<app>.seed` of every installed app so its seeders register (apps without one are skipped)."""
    for config in apps.get_app_configs():
        module = f"{config.name}.seed"
        try:
            import_module(module)
        except ModuleNotFoundError as exc:
            if exc.name != module:
                raise


def seeders(only: str | None = None, *, story: bool = False) -> list[Seeder]:
    discover()
    chosen = [
        s for s in _registry.values() if (s.name == only if only else not s.on_request and (story or not s.story))
    ]
    return sorted(chosen, key=lambda s: (s.order, s.name))


@contextmanager
def as_of(moment: datetime) -> Iterator[None]:
    """Let `timezone.now()` answer `moment`, so a seeder can write a history that lies in the past. Only for seeders:
    the process is the seed command's own, and no service or API can backdate anything (D-079)."""
    real = timezone.now
    timezone.now = lambda: moment
    try:
        yield
    finally:
        timezone.now = real
