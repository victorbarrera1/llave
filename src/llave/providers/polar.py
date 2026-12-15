"""Polar (polar.sh) license keys through its public customer-portal endpoints.

Activations are tied to this machine with a ``machine`` condition, so a key
activated on one computer doesn't validate on another, and Polar's activation
limit becomes a real per-device limit. No API token is shipped in your tool.
"""

from __future__ import annotations

from ..http import Transport, call
from .base import Grant, Provider, Rejected, check_not_expired, parse_time

PRODUCTION = "https://api.polar.sh"
SANDBOX = "https://sandbox-api.polar.sh"


def _detail(data: dict) -> str:
    detail = data.get("detail")
    if isinstance(detail, list) and detail:
        detail = detail[0].get("msg", "")
    return str(detail or data.get("error") or "").strip()


class Polar(Provider):
    name = "polar"

    def __init__(
        self,
        organization_id: str,
        plan: str = "pro",
        benefit_plans: dict[str, str] | None = None,
        sandbox: bool = False,
        transport: Transport | None = None,
    ):
        super().__init__(transport)
        self.organization_id = organization_id
        self.plan = plan
        self.benefit_plans = benefit_plans or {}
        self.base = SANDBOX if sandbox else PRODUCTION

    def _url(self, action: str) -> str:
        return f"{self.base}/v1/customer-portal/license-keys/{action}"

    def _grant(self, license_key: dict, activation_id: str) -> Grant:
        status = license_key.get("status", "granted")
        if status != "granted":
            raise Rejected(status, f"This license key is {status}.")
        customer = license_key.get("customer") or {}
        grant = Grant(
            plan=self.benefit_plans.get(str(license_key.get("benefit_id")), self.plan),
            expires_at=parse_time(license_key.get("expires_at")),
            customer=str(customer.get("email") or customer.get("name") or ""),
            activation_id=activation_id,
        )
        return check_not_expired(grant)

    def activate(self, key: str, label: str, fingerprint: str) -> Grant:
        status, data = call(
            self.transport,
            "POST",
            self._url("activate"),
            json_body={
                "key": key,
                "organization_id": self.organization_id,
                "label": label,
                "conditions": {"machine": fingerprint},
            },
        )
        if status == 404:
            raise Rejected("not-found", "This license key doesn't exist. Check it against your receipt.")
        if status == 403:
            message = _detail(data) or "This key can't be activated (revoked, expired or out of activations)."
            reason = "limit" if "limit" in message.lower() else "not-permitted"
            raise Rejected(reason, message)
        if status != 200:
            raise Rejected("error", _detail(data) or f"Polar answered {status}.")
        return self._grant(data.get("license_key") or {}, str(data.get("id", "")))

    def validate(self, key: str, activation_id: str, fingerprint: str) -> Grant:
        status, data = call(
            self.transport,
            "POST",
            self._url("validate"),
            json_body={
                "key": key,
                "organization_id": self.organization_id,
                "activation_id": activation_id or None,
                "conditions": {"machine": fingerprint},
            },
        )
        if status == 404:
            raise Rejected(
                "revoked", "This license is no longer valid on this computer (revoked or expired)."
            )
        if status != 200:
            raise Rejected("error", _detail(data) or f"Polar answered {status}.")
        return self._grant(data, activation_id)

    def deactivate(self, key: str, activation_id: str) -> None:
        status, data = call(
            self.transport,
            "POST",
            self._url("deactivate"),
            json_body={"key": key, "organization_id": self.organization_id, "activation_id": activation_id},
        )
        if status not in (200, 204, 404):
            raise Rejected("error", _detail(data) or f"Polar answered {status}.")
