"""Lemon Squeezy's License API.

Lemon Squeezy stopped taking new stores on 16 Nov 2026 and stops charging on
31 Mar 2027. Use this provider to keep current customers working while you
move: build a legacy allowlist (``llave legacy``) so their keys keep working
offline after the shutdown.
"""

from __future__ import annotations

from ..http import Transport, call
from .base import Grant, Provider, Rejected, check_not_expired, parse_time

BASE = "https://api.lemonsqueezy.com/v1/licenses"


class LemonSqueezy(Provider):
    name = "lemonsqueezy"

    def __init__(
        self,
        product_id: int | str,
        store_id: int | str | None = None,
        plan: str = "pro",
        transport: Transport | None = None,
    ):
        super().__init__(transport)
        self.product_id = str(product_id)
        self.store_id = str(store_id) if store_id is not None else None
        self.plan = plan

    def _grant(self, data: dict, activation_id: str) -> Grant:
        meta = data.get("meta") or {}
        # Without this check, a key bought for any product in any store would unlock your tool.
        if str(meta.get("product_id")) != self.product_id or (
            self.store_id is not None and str(meta.get("store_id")) != self.store_id
        ):
            raise Rejected("wrong-product", "This key was sold for a different product.")
        license_key = data.get("license_key") or {}
        status = license_key.get("status", "active")
        if status in ("disabled", "expired"):
            raise Rejected(status, f"This license key is {status}.")
        grant = Grant(
            plan=self.plan,
            expires_at=parse_time(license_key.get("expires_at")),
            customer=str(meta.get("customer_email") or meta.get("customer_name") or ""),
            activation_id=activation_id,
        )
        return check_not_expired(grant)

    def activate(self, key: str, label: str, fingerprint: str) -> Grant:
        status, data = call(
            self.transport, "POST", f"{BASE}/activate", form={"license_key": key, "instance_name": label}
        )
        if status == 404:
            raise Rejected("not-found", "This license key doesn't exist. Check it against your receipt.")
        if not data.get("activated"):
            message = str(data.get("error") or f"Lemon Squeezy answered {status}.")
            raise Rejected("limit" if "limit" in message.lower() else "not-permitted", message)
        return self._grant(data, str((data.get("instance") or {}).get("id", "")))

    def validate(self, key: str, activation_id: str, fingerprint: str) -> Grant:
        form = {"license_key": key}
        if activation_id:
            form["instance_id"] = activation_id
        status, data = call(self.transport, "POST", f"{BASE}/validate", form=form)
        if status == 404 or not data.get("valid"):
            raise Rejected("revoked", str(data.get("error") or "This license is no longer valid."))
        return self._grant(data, activation_id)

    def deactivate(self, key: str, activation_id: str) -> None:
        if not activation_id:
            return
        status, data = call(
            self.transport,
            "POST",
            f"{BASE}/deactivate",
            form={"license_key": key, "instance_id": activation_id},
        )
        if status not in (200, 404) or (status == 200 and not data.get("deactivated", True)):
            raise Rejected("error", str(data.get("error") or f"Lemon Squeezy answered {status}."))
