"""The kinds of data that can be imported (3.5, 4.2). `ENTITIES` maps `ImportEntity` values to their handlers."""

from .inventory import ENTITIES as INVENTORY
from .masterdata import ENTITIES as MASTERDATA
from .warehouses import ENTITIES as WAREHOUSES

ENTITIES = {**MASTERDATA, **WAREHOUSES, **INVENTORY}

__all__ = ["ENTITIES"]
