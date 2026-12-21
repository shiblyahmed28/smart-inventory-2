"""Templates written by administrators are untrusted: they see the event's values and nothing else."""

from __future__ import annotations

import pytest

from core.notifications import sandbox


@pytest.mark.parametrize("expression", ["settings.SECRET_KEY", "settings", "request.user", "SECRET_KEY"])
def test_django_settings_render_as_nothing(expression, settings):
    settings.SECRET_KEY = "marker-that-must-not-appear"
    assert sandbox.render("[{{ " + expression + " }}]", {"user_name": "Abul"}) == "[]"


@pytest.mark.parametrize(
    "source",
    [
        "{% load static %}",
        "{% include 'admin/base.html' %}",
        "{% extends 'admin/base.html' %}",
        "{% debug %}",
        "{% now 'Y' %}",
        "{% autoescape off %}{{ x }}{% endautoescape %}",
        "{{ x|safe }}",
        "{{ x|pprint }}",
    ],
)
def test_tags_and_filters_outside_the_whitelist_do_not_compile(source):
    assert sandbox.check(source)


def test_values_are_escaped():
    assert sandbox.render("{{ x }}", {"x": "<script>alert(1)</script>"}) == "&lt;script&gt;alert(1)&lt;/script&gt;"


def test_whitelisted_tags_and_filters_work():
    source = '{% if x %}{{ x|upper }}{% endif %} {{ y|default:"none" }}{% for i in items %}{{ i }}{% endfor %}'
    assert sandbox.check(source) is None
    assert sandbox.render(source, {"x": "abc", "y": "", "items": [1, 2]}) == "ABC none12"
