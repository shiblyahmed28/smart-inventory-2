"""Writes of the audit app. `record` and `diff` are what other apps call (see log.py)."""

from .log import diff, mask, record, snapshot

__all__ = ["diff", "mask", "record", "snapshot"]
