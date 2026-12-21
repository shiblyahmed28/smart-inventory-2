"""Feet-inches text ↔ decimal feet (CR-103)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from core.common.lengths import format_ft_in, parse_ft_in


@pytest.mark.parametrize(
    ("text", "feet"),
    [
        ("712'-6\"", "712.5"),
        ("712\u2032-6\u2033", "712.5"),
        ("712-6", "712.5"),
        ("712' 6", "712.5"),
        ("712.5", "712.5"),
        ("712'", "712"),
        ('6"', "0.5"),
        ("712-6.5", "712.541667"),
        ("৭১২-৬", "712.5"),
        ("-1-6", "-1.5"),
    ],
)
def test_parse(text: str, feet: str) -> None:
    assert parse_ft_in(text) == Decimal(feet)


@pytest.mark.parametrize("text", ["", "abc", "712-12", "7-6-1", "1,5", "'", "1'-6\"x"])
def test_parse_refuses(text: str) -> None:
    assert parse_ft_in(text) is None


@pytest.mark.parametrize(
    ("feet", "text"),
    [
        ("712.5", "712\u2032-6\u2033"),
        ("712.541667", "712\u2032-6.5\u2033"),
        ("0.5", "0\u2032-6\u2033"),
        ("3", "3\u2032-0\u2033"),
        ("2.999999", "3\u2032-0\u2033"),
        ("-1.5", "-1\u2032-6\u2033"),
        ("0", "0\u2032-0\u2033"),
    ],
)
def test_format(feet: str, text: str) -> None:
    assert format_ft_in(Decimal(feet)) == text


def test_every_eighth_inch_round_trips() -> None:
    for eighths in range(0, 12 * 8 * 3):
        stored = parse_ft_in(f"{eighths // 96}-{Decimal(eighths % 96) / 8}")
        assert stored is not None
        assert parse_ft_in(format_ft_in(stored)) == stored
