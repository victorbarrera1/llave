"""Keys you sign yourself. No server, no account, works without internet."""

from __future__ import annotations

from ..keys import InvalidKey, verify_key
from .base import Grant, Provider, Rejected


class Offline(Provider):
    """Checks ``LLAVE-`` keys against the public key you ship with your tool.

    Sell with any checkout (Stripe Payment Links, Mercado Pago, Ko-fi, a bank
    transfer...) and send the buyer a key made with ``llave issue``.
    """

    name = "offline"

    def __init__(self, public_key: str, app: str):
        super().__init__(transport=None)
        self.public_key = public_key
        self.app = app

    def _grant(self, key: str) -> Grant:
        try:
            claims = verify_key(self.public_key, key, app=self.app)
        except InvalidKey as err:
            raise Rejected(err.reason, str(err)) from err
        except ValueError as err:
            raise Rejected("malformed", str(err)) from err
        return Grant(
            plan=claims.plan,
            features=claims.features,
            expires_at=float(claims.exp) if claims.exp is not None else None,
            customer=claims.sub,
            activation_id="offline",
        )

    def activate(self, key: str, label: str, fingerprint: str) -> Grant:
        return self._grant(key)

    def validate(self, key: str, activation_id: str, fingerprint: str) -> Grant:
        return self._grant(key)
