"""The part your tool talks to: is this machine licensed, and for what?

from llave import Gate, Offline

gate = Gate("haiku", Offline(PUBLIC_KEY, "haiku"), buy_url="https://buy.stripe.com/...")

if gate.has("pro"):
    ...  # paid feature
"""

from __future__ import annotations

import functools
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

from . import machine
from .http import Unavailable
from .providers.base import Provider, Rejected
from .store import Store

HOUR = 3600
DAY = 86400


@dataclass
class License:
    app: str
    provider: str
    plan: str
    features: tuple[str, ...] = field(default_factory=tuple)
    customer: str = ""
    expires_at: float | None = None
    activation_id: str = ""
    key_hint: str = ""
    validated_at: float = 0.0
    offline: bool = False

    def has(self, feature: str | None = None) -> bool:
        return feature is None or feature == self.plan or feature in self.features

    def expires_text(self) -> str:
        if self.expires_at is None:
            return "never expires"
        when = datetime.fromtimestamp(self.expires_at, tz=timezone.utc).strftime("%Y-%m-%d")
        return f"expires {when}"


class LicenseRequired(Exception):
    """Raised by :meth:`Gate.require` when this machine can't use a feature."""


_PROVIDER_NAMES = {
    "offline": "signed key",
    "polar": "Polar",
    "gumroad": "Gumroad",
    "lemonsqueezy": "Lemon Squeezy",
}


def provider_label(name: str) -> str:
    """``anyof:polar+offline`` -> ``Polar or signed key``."""
    parts = name.removeprefix("anyof:").split("+")
    return " or ".join(_PROVIDER_NAMES.get(part, part) for part in parts)


def _hint(key: str) -> str:
    key = "".join(key.split())
    return f"...{key[-6:]}" if len(key) > 6 else "..."


class Gate:
    """Decides what this machine may use, and remembers it between runs.

    ``plans`` maps a plan name to the features it unlocks, e.g.
    ``{"pro": ["export", "batch"]}``. A license always unlocks its own plan name.

    The provider is asked again every ``recheck_hours``. If it can't be reached,
    the tool keeps working for ``grace_days`` since the last good answer.
    """

    def __init__(
        self,
        app: str,
        provider: Provider,
        *,
        buy_url: str = "",
        plans: dict[str, list[str]] | None = None,
        grace_days: float = 7,
        recheck_hours: float = 24,
        activate_hint: str | None = None,
        store: Store | None = None,
        fingerprint: str | None = None,
        label: str | None = None,
        clock: Callable[[], float] = time.time,
    ):
        self.app = app
        self.provider = provider
        self.buy_url = buy_url
        self.plans = plans or {}
        self.grace = grace_days * DAY
        self.recheck = recheck_hours * HOUR
        self.activate_hint = activate_hint or f"{app} license activate <your-key>"
        self.fingerprint = fingerprint or machine.fingerprint(app)
        self.label = label or machine.label()
        self.store = store or Store(app, self.fingerprint)
        self.clock = clock
        self.last_error = ""
        self._cached: License | None = None
        self._checked = False

    # -- reading --------------------------------------------------------------

    def _license(self, record: dict) -> License:
        plan = record.get("plan", "pro")
        features = tuple(dict.fromkeys([*record.get("features", []), *self.plans.get(plan, [])]))
        return License(
            app=self.app,
            provider=record.get("provider", self.provider.name),
            plan=plan,
            features=features,
            customer=record.get("customer", ""),
            expires_at=record.get("expires_at"),
            activation_id=record.get("activation_id", ""),
            key_hint=_hint(record.get("key", "")),
            validated_at=record.get("validated_at", 0.0),
            offline=record.get("offline", False),
        )

    def _record(self, key: str, grant, now: float) -> dict:
        return {
            "app": self.app,
            "provider": self.provider.name,
            "key": key,
            "plan": grant.plan,
            "features": list(grant.features),
            "customer": grant.customer,
            "expires_at": grant.expires_at,
            "activation_id": grant.activation_id,
            "validated_at": now,
            "last_ok": now,
            "offline": False,
        }

    @staticmethod
    def _checked_grant(grant, now: float):
        if grant.expired(now):
            raise Rejected("expired", "This license has expired. Renew it to keep using the paid features.")
        return grant

    def status(self, refresh: bool = False) -> License | None:
        """This machine's license, re-checked with the provider when it's due."""
        self.last_error = ""
        record = self.store.load()
        if not record or record.get("app") != self.app or record.get("provider") != self.provider.name:
            return None
        now = self.clock()
        validated_at = float(record.get("validated_at", 0))
        expires_at = record.get("expires_at")
        due = (
            refresh
            or now - validated_at >= self.recheck
            or validated_at > now + HOUR  # clock went backwards
            or (expires_at is not None and now >= expires_at)
        )
        if not due:
            return self._license(record)
        try:
            grant = self._checked_grant(
                self.provider.validate(record["key"], record.get("activation_id", ""), self.fingerprint), now
            )
        except Rejected as err:
            self.store.clear()
            self.last_error = str(err)
            return None
        except Unavailable as err:
            last_ok = float(record.get("last_ok", validated_at))
            still_valid = expires_at is None or now < expires_at
            if still_valid and 0 <= now - last_ok <= self.grace:
                record["offline"] = True
                self.store.save(record)
                return self._license(record)
            days = int(self.grace // DAY)
            self.last_error = (
                f"Couldn't check your license for over {days} days ({err}). Connect to the internet."
            )
            return None
        fresh = self._record(record["key"], grant, now)
        self.store.save(fresh)
        return self._license(fresh)

    @property
    def license(self) -> License | None:
        """Same as :meth:`status`, but asked at most once per run."""
        if not self._checked:
            self._cached = self.status()
            self._checked = True
        return self._cached

    def has(self, feature: str | None = None) -> bool:
        lic = self.license
        return lic is not None and lic.has(feature)

    def require(self, feature: str | None = None) -> License:
        lic = self.license
        if lic is not None and lic.has(feature):
            return lic
        raise LicenseRequired(self.locked_message(feature))

    def requires(self, feature: str | None = None):
        """Decorator for a command that needs a license. Exits with a friendly message."""

        def wrap(func):
            @functools.wraps(func)
            def inner(*args, **kwargs):
                try:
                    self.require(feature)
                except LicenseRequired as err:
                    raise SystemExit(str(err)) from None
                return func(*args, **kwargs)

            return inner

        return wrap

    def locked_message(self, feature: str | None = None) -> str:
        what = f"'{feature}'" if feature else "This"
        lines = [f"{what} is part of the paid version of {self.app}."]
        if self.last_error:
            lines.append(self.last_error)
        if self.buy_url:
            lines.append(f"Get a license: {self.buy_url}")
        lines.append(f"Then run: {self.activate_hint}")
        return "\n".join(lines)

    # -- changing -------------------------------------------------------------

    def activate(self, key: str, label: str | None = None) -> License:
        """Activate ``key`` on this machine. Raises ``Rejected`` or ``Unavailable``."""
        key = "".join(key.split())
        if not key:
            raise Rejected("empty", "Paste the license key from your receipt.")
        now = self.clock()
        grant = self._checked_grant(self.provider.activate(key, label or self.label, self.fingerprint), now)
        record = self._record(key, grant, now)
        self.store.save(record)
        self._cached, self._checked = self._license(record), True
        return self._cached

    def deactivate(self) -> bool:
        """Free this machine's seat and forget the key. Returns whether one was active."""
        record = self.store.load()
        if not record:
            return False
        try:
            self.provider.deactivate(record["key"], record.get("activation_id", ""))
        finally:
            self.store.clear()
            self._cached, self._checked = None, True
        return True

    # -- a ready-made "license" command for your CLI ---------------------------

    def run_cli(self, argv: list[str]) -> int:
        """Handle ``activate <key>``, ``status`` and ``deactivate``. Returns an exit code.

        Wire it as a subcommand: ``mytool license activate <key>``.
        """
        command, *rest = argv or ["status"]
        if command == "activate":
            if not rest:
                print(f"Usage: {self.activate_hint}")
                return 2
            try:
                lic = self.activate(" ".join(rest))
            except Rejected as err:
                print(f"Activation failed: {err}")
                return 1
            except Unavailable as err:
                print(f"Couldn't reach the license service: {err}")
                return 1
            who = f" for {lic.customer}" if lic.customer else ""
            print(f"Activated {self.app} ({lic.plan}){who}. It {lic.expires_text()}.")
            return 0
        if command == "status":
            lic = self.status(refresh="--refresh" in rest)
            if lic is None:
                print(self.last_error or f"No license on this computer. {self.app} runs in free mode.")
                if self.buy_url:
                    print(f"Get a license: {self.buy_url}")
                return 1
            print(f"{self.app}: {lic.plan} license ({provider_label(lic.provider)}), key {lic.key_hint}")
            if lic.customer:
                print(f"Licensed to: {lic.customer}")
            print(f"It {lic.expires_text()}.")
            if lic.features:
                print(f"Unlocks: {', '.join(lic.features)}")
            if lic.offline:
                print("Working offline: couldn't reach the license service, will check again next run.")
            return 0
        if command == "deactivate":
            try:
                had = self.deactivate()
            except (Rejected, Unavailable) as err:
                print(f"Removed the license from this computer, but the service said: {err}")
                return 1
            print("License removed from this computer." if had else "There was no license on this computer.")
            return 0
        print("Usage: license [activate <key> | status | deactivate]")
        return 2

    def to_dict(self) -> dict:
        lic = self.license
        return asdict(lic) if lic else {}
