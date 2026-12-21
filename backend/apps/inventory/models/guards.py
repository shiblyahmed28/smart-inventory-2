"""Python guards of the ledger. The database triggers (migrations 0002, 0004 and 0008) are the real protection;
these make a mistake fail early, in code, with a clear message, before a statement reaches the database."""

from __future__ import annotations

from typing import Any, NoReturn, Self

from django.db import models


class LedgerImmutableError(RuntimeError):
    """A posted ledger row was about to be changed or removed. Corrections are reversal transactions."""


def refuse(what: str) -> NoReturn:
    raise LedgerImmutableError(
        f"{what} is part of the ledger and is never updated or deleted: post a reversal instead."
    )


class AppendOnlyQuerySet[M: models.Model](models.QuerySet[M]):
    """No update, no delete, no bulk update. Reads and `create` / `bulk_create` are the only writes."""

    label = "A ledger row"

    def update(self, **kwargs: Any) -> NoReturn:
        refuse(self.label)

    def delete(self) -> NoReturn:
        refuse(self.label)

    def bulk_update(self, *args: Any, **kwargs: Any) -> NoReturn:
        refuse(self.label)

    def for_org(self, organization: Any) -> Self:
        return self.filter(organization_id=getattr(organization, "pk", organization))
