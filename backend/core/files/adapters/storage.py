"""Where attachment bytes live. `local`: a directory on a Docker volume (default). `mock`: in memory (tests).

Chosen by `settings.ADAPTERS["file_storage"]`. FUTURE(14.3): an S3/MinIO implementation of the same interface.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import BinaryIO

from django.conf import settings

from core.common.adapters import Adapter, registry


class FileStorage(Adapter):
    def save(self, key: str, data: bytes) -> None:
        raise NotImplementedError

    def open(self, key: str) -> BinaryIO:
        """A readable binary stream. Raises `FileNotFoundError` when there is nothing under `key`."""
        raise NotImplementedError

    def delete(self, key: str) -> None:
        """Only for undoing a `save` whose database row could not be written."""
        raise NotImplementedError


class MockFileStorage(FileStorage):
    files: dict[str, bytes] = {}

    @classmethod
    def clear(cls) -> None:
        cls.files.clear()

    def save(self, key: str, data: bytes) -> None:
        self.files[key] = data

    def open(self, key: str) -> BinaryIO:
        if key not in self.files:
            raise FileNotFoundError(key)
        return io.BytesIO(self.files[key])

    def delete(self, key: str) -> None:
        self.files.pop(key, None)


class LocalFileStorage(FileStorage):
    def _path(self, key: str) -> Path:
        root = Path(settings.ATTACHMENTS_ROOT).resolve()
        path = (root / key).resolve()
        if not path.is_relative_to(root):
            raise ValueError("Storage key escapes the attachments directory")
        return path

    def save(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as handle:  # never overwrite an existing file
            handle.write(data)

    def open(self, key: str) -> BinaryIO:
        return self._path(key).open("rb")

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


registry.register("file_storage", "mock", MockFileStorage)
registry.register("file_storage", "local", LocalFileStorage)
