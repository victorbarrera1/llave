"""What every license provider does: activate, validate, deactivate."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

from ..http import Transport, Unavailable, urllib_transport

__all__ = ["Grant", "Provider", "Rejected", "Unavailable", "parse_time"]


class Rejected(Exception):
    """The provider answered, and the answer is no."""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


@dataclass
class Grant:
    """What a valid key gives the buyer on this machine."""

    plan: str = "pro"
    features: tuple[str, ...] = field(default_factory=tuple)
    expires_at: float | None = None
    customer: str = ""
    activation_id: str = ""

    def expired(self, now: float | None = None) -> bool:
        return self.expires_at is not None and (time.time() if now is None else now) >= self.expires_at


def parse_time(value) -> float | None:
    """ISO 8601 (with ``Z`` or an offset) or epoch seconds to epoch seconds."""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace("Z", "+00:00")
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.timestamp()


class Provider:
    name = "base"

    def __init__(self, transport: Transport | None = None):
        self.transport = transport or urllib_transport

    def activate(self, key: str, label: str, fingerprint: str) -> Grant:
        raise NotImplementedError

    def validate(self, key: str, activation_id: str, fingerprint: str) -> Grant:
        raise NotImplementedError

    def deactivate(self, key: str, activation_id: str) -> None:
        """Free this machine's seat. Providers without seats do nothing."""


def check_not_expired(grant: Grant) -> Grant:
    if grant.expired():
        raise Rejected("expired", "This license has expired. Renew it to keep using the paid features.")
    return grant
