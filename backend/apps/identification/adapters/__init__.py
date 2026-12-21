"""How labels come out. `file`: a PDF or a ZPL text the person downloads. `mock`: keeps what was asked for (tests).

Chosen by `settings.ADAPTERS["label_printer"]`. FUTURE(16.1): a network printer that takes the same ZPL."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from core.common.adapters import Adapter, registry

from ..models import LabelTemplate, PrintFormat


@dataclass(frozen=True)
class Label:
    value: str  # what the Code 128 says
    qr: str
    text: dict[str, tuple[str, str]]  # field -> (English, Bangla)


@dataclass(frozen=True)
class Rendered:
    content: bytes
    content_type: str
    filename: str


class LabelPrinterAdapter(Adapter):
    def render(self, template: LabelTemplate, labels: Sequence[Label], fmt: str) -> Rendered:
        raise NotImplementedError


class FileLabelPrinter(LabelPrinterAdapter):
    def render(self, template: LabelTemplate, labels: Sequence[Label], fmt: str) -> Rendered:
        from .pdf import pdf
        from .zpl import zpl

        if fmt == PrintFormat.ZPL:
            return Rendered(zpl(template, labels), "text/plain; charset=utf-8", "labels.zpl")
        return Rendered(pdf(template, labels), "application/pdf", "labels.pdf")


class MockLabelPrinter(LabelPrinterAdapter):
    printed: list[tuple[str, list[Label], str]] = []

    @classmethod
    def clear(cls) -> None:
        cls.printed.clear()

    def render(self, template: LabelTemplate, labels: Sequence[Label], fmt: str) -> Rendered:
        self.printed.append((template.code, list(labels), fmt))
        return Rendered(b"mock labels", "text/plain; charset=utf-8", "labels.txt")


registry.register("label_printer", "file", FileLabelPrinter)
registry.register("label_printer", "mock", MockLabelPrinter)
