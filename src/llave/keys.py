"""Offline license keys signed with Ed25519.

A key looks like ``LLAVE-<payload>.<signature>``, both parts base64url without
padding. The payload is a small JSON object with the app it belongs to, who
bought it, the plan and an optional expiry. Anyone can read a key, nobody can
forge one without the seller's private key, and checking it needs no network.
"""

from __future__ import annotations

import base64
import hashlib
import json
import time
from dataclasses import dataclass, field

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat

PREFIX = "LLAVE-"
VERSION = 1
DAY = 86400


class InvalidKey(ValueError):
    """The key is malformed, forged, for another app or expired."""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True)
class Claims:
    app: str
    sub: str
    plan: str
    iat: int
    exp: int | None = None
    kid: str = ""
    features: tuple[str, ...] = field(default_factory=tuple)

    def expired(self, now: float | None = None) -> bool:
        return self.exp is not None and (time.time() if now is None else now) >= self.exp

    def to_dict(self) -> dict:
        data = {"v": VERSION, "app": self.app, "sub": self.sub, "plan": self.plan, "iat": self.iat}
        if self.exp is not None:
            data["exp"] = self.exp
        if self.kid:
            data["kid"] = self.kid
        if self.features:
            data["ft"] = list(self.features)
        return data

    @classmethod
    def from_dict(cls, data: dict) -> Claims:
        return cls(
            app=str(data["app"]),
            sub=str(data.get("sub", "")),
            plan=str(data.get("plan", "pro")),
            iat=int(data.get("iat", 0)),
            exp=int(data["exp"]) if data.get("exp") is not None else None,
            kid=str(data.get("kid", "")),
            features=tuple(str(f) for f in data.get("ft", ())),
        )


def b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def b64d(text: str) -> bytes:
    text = text.strip()
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def canonical(data: dict) -> bytes:
    """The exact bytes that get signed: sorted keys, no spaces, UTF-8."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def generate_keypair() -> tuple[str, str]:
    """Return ``(private_key, public_key)`` as base64url text.

    Keep the private key secret (it mints licenses). Ship the public key inside
    your tool (it can only check them).
    """
    private = Ed25519PrivateKey.generate()
    raw_private = private.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    raw_public = private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return b64e(raw_private), b64e(raw_public)


def load_private_key(text: str) -> Ed25519PrivateKey:
    try:
        raw = b64d(text)
        if len(raw) != 32:
            raise ValueError
        return Ed25519PrivateKey.from_private_bytes(raw)
    except (ValueError, TypeError) as exc:
        raise ValueError("not a llave private key (expected 32 bytes in base64url)") from exc


def load_public_key(text: str) -> Ed25519PublicKey:
    try:
        raw = b64d(text)
        if len(raw) != 32:
            raise ValueError
        return Ed25519PublicKey.from_public_bytes(raw)
    except (ValueError, TypeError) as exc:
        raise ValueError("not a llave public key (expected 32 bytes in base64url)") from exc


def public_key_of(private_key: str) -> str:
    raw = load_private_key(private_key).public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return b64e(raw)


def sign(private_key: str, data: dict) -> str:
    return b64e(load_private_key(private_key).sign(canonical(data)))


def check_signature(public_key: str, data: dict, signature: str) -> bool:
    try:
        load_public_key(public_key).verify(b64d(signature), canonical(data))
        return True
    except (InvalidSignature, ValueError):
        return False


def issue_key(
    private_key: str,
    app: str,
    sub: str,
    plan: str = "pro",
    days: float | None = None,
    features: list[str] | tuple[str, ...] = (),
    now: float | None = None,
    kid: str | None = None,
) -> str:
    """Mint a license key. ``days=None`` means it never expires.

    The same inputs always produce the same key (Ed25519 is deterministic),
    which lets a server hand out a key again without storing it.
    """
    if not app:
        raise ValueError("app is required")
    iat = int(time.time() if now is None else now)
    if kid is None:
        kid = hashlib.sha256(f"{app}|{sub}|{plan}|{iat}".encode()).hexdigest()[:10]
    claims = Claims(
        app=app,
        sub=sub,
        plan=plan,
        iat=iat,
        exp=iat + int(days * DAY) if days is not None else None,
        kid=kid,
        features=tuple(features),
    )
    data = claims.to_dict()
    return f"{PREFIX}{b64e(canonical(data))}.{sign(private_key, data)}"


def looks_like_key(text: str) -> bool:
    return text.strip().startswith(PREFIX)


def decode_key(key: str) -> tuple[dict, str]:
    """Split a key into its payload and signature without checking anything."""
    key = "".join(key.split())
    if not key.startswith(PREFIX) or "." not in key:
        raise InvalidKey("malformed", "This doesn't look like a llave key (it should start with LLAVE-).")
    body, _, signature = key[len(PREFIX) :].partition(".")
    try:
        data = json.loads(b64d(body))
        if not isinstance(data, dict) or "app" not in data:
            raise ValueError
    except ValueError as exc:
        raise InvalidKey("malformed", "This key is damaged. Copy it again from your receipt.") from exc
    return data, signature


def verify_key(public_key: str, key: str, app: str | None = None, now: float | None = None) -> Claims:
    """Check a key's signature, app and expiry. Raises :class:`InvalidKey`."""
    data, signature = decode_key(key)
    if int(data.get("v", 0)) > VERSION:
        raise InvalidKey("unsupported", "This key needs a newer version of the tool.")
    if not check_signature(public_key, data, signature):
        raise InvalidKey("forged", "This key wasn't issued by the seller of this tool.")
    claims = Claims.from_dict(data)
    if app is not None and claims.app != app:
        raise InvalidKey("wrong-app", f"This key is for '{claims.app}', not '{app}'.")
    if claims.expired(now):
        raise InvalidKey("expired", "This key has expired. Renew it to keep using the paid features.")
    return claims
