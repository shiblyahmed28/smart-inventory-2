"""The only tags and filters a notification template can use. Admin-written templates are untrusted input: they get no
`load`, `include`, `extends`, `debug` or `safe`, and their context holds nothing but the event's display values."""

from django import template
from django.template import Context, Engine, TemplateSyntaxError, defaultfilters, defaulttags

register = template.Library()

for _name in ("if", "for", "with", "firstof", "comment"):
    register.tags[_name] = defaulttags.register.tags[_name]

for _name in (
    "default", "default_if_none", "upper", "lower", "title", "capfirst", "truncatechars", "length", "join",
    "pluralize", "yesno",
):  # fmt: skip
    register.filters[_name] = defaultfilters.register.filters[_name]


class SandboxEngine(Engine):
    default_builtins = ["core.notifications.sandbox"]


_engine: SandboxEngine | None = None


def _get_engine() -> SandboxEngine:
    global _engine
    if _engine is None:
        _engine = SandboxEngine(dirs=[], app_dirs=False, loaders=[], autoescape=True, string_if_invalid="")
    return _engine


def check(source: str) -> str | None:
    """None if `source` compiles in the sandbox, otherwise the reason it does not."""
    try:
        _get_engine().from_string(source)
    except TemplateSyntaxError as exc:
        return str(exc)[:300]
    return None


def render(source: str, data: dict[str, object]) -> str:
    """Render with autoescaping on: the result is safe to place into HTML."""
    return str(_get_engine().from_string(source).render(Context(data, autoescape=True)))
