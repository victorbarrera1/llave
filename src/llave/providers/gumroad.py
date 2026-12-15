"""Gumroad license keys through ``POST /v2/licenses/verify``.

Gumroad only counts uses globally and can't tell machines apart, so
``max_uses`` is a soft seat limit. Refunded, charged-back, disputed and
lapsed subscription purchases are rejected even though the key "exists".
"""

from __future__ import annotations

from ..http import Transport, call
from .base import Grant, Provider, Rejected

VERIFY = "https://api.gumroad.com/v2/licenses/verify"


class Gumroad(Provider):
    name = "gumroad"

    def __init__(
        self,
        product_id: str,
        plan: str = "pro",
        max_uses: int | None = None,
        transport: Transport | None = None,
    ):
        super().__init__(transport)
        self.product_id = product_id
        self.plan = plan
        self.max_uses = max_uses

    def _verify(self, key: str, count: bool) -> Grant:
        status, data = call(
            self.transport,
            "POST",
            VERIFY,
            form={
                "product_id": self.product_id,
                "license_key": key,
                "increment_uses_count": "true" if count else "false",
            },
        )
        if not data.get("success"):
            message = str(data.get("message") or "This license key doesn't exist for this product.")
            raise Rejected("not-found", message)
        purchase = data.get("purchase") or {}
        for flag, reason in (
            ("refunded", "refunded"),
            ("chargebacked", "charged back"),
            ("disputed", "disputed"),
        ):
            if purchase.get(flag):
                raise Rejected(flag, f"This purchase was {reason}, so the key no longer works.")
        if purchase.get("subscription_ended_at") or purchase.get("subscription_failed_at"):
            raise Rejected(
                "subscription", "The subscription for this key isn't active. Renew it to continue."
            )
        uses = int(data.get("uses") or 0)
        if count and self.max_uses is not None and uses > self.max_uses:
            raise Rejected(
                "limit", f"This key has been activated {uses} times, the limit is {self.max_uses}."
            )
        return Grant(plan=self.plan, customer=str(purchase.get("email") or ""), activation_id="gumroad")

    def activate(self, key: str, label: str, fingerprint: str) -> Grant:
        return self._verify(key, count=True)

    def validate(self, key: str, activation_id: str, fingerprint: str) -> Grant:
        return self._verify(key, count=False)
