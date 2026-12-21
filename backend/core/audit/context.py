"""Who is calling, for audit entries: IP address and user agent of the current request (empty outside a request)."""

from __future__ import annotations

import ipaddress
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ClientInfo:
    ip: str | None = None
    user_agent: str = ""


client_var: ContextVar[ClientInfo | None] = ContextVar("audit_client", default=None)


def client_info(request: Any) -> ClientInfo:
    """The client address is the last `X-Forwarded-For` entry (the one our own proxy appended; earlier entries are
    whatever the client claimed), else the peer address."""
    meta = request.META
    forwarded = str(meta.get("HTTP_X_FORWARDED_FOR", "")).rsplit(",", 1)[-1].strip()
    ip: str | None = None
    for candidate in (forwarded, str(meta.get("REMOTE_ADDR", ""))):
        try:
            ip = str(ipaddress.ip_address(candidate))
            break
        except ValueError:
            continue
    return ClientInfo(ip=ip, user_agent=str(meta.get("HTTP_USER_AGENT", "")).replace("\x00", "")[:500])
