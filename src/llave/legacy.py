"""Keep old customers working after you leave a store (hello, Lemon Squeezy).

Export the license keys you already sold to a CSV, run ``llave legacy``, and
ship the resulting ``legacy.json`` with your tool. It holds only SHA-256 hashes
of the keys, signed with your llave private key, so it can sit in a public
repository: nobody can read a key out of it or add one to it.
"""

from __future__ import annotations

import csv
import hashlib
import json
import time
from pathlib import Path

from .keys import check_signature, sign

_KEY_COLUMNS = {"key", "licensekey", "license", "licensekeys", "licensecode", "serial"}


def normalize(key: str) -> str:
    return "".join(key.split())


def key_hash(app: str, key: str) -> str:
    return hashlib.sha256(f"{app}:{normalize(key)}".encode()).hexdigest()


def _norm_header(name: str) -> str:
    return "".join(ch for ch in name.lower() if ch.isalnum())


def read_keys_csv(path: str | Path, column: str | None = None) -> list[str]:
    """License keys from a store's CSV export (Lemon Squeezy, Gumroad, Polar...)."""
    with open(path, encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        headers = reader.fieldnames or []
        if column is None:
            matches = [h for h in headers if _norm_header(h) in _KEY_COLUMNS]
            if not matches and len(headers) == 1:
                matches = headers
            if not matches:
                raise ValueError(f"Couldn't find the key column in {list(headers)}. Pass --column.")
            column = matches[0]
        elif column not in headers:
            raise ValueError(f"No column '{column}' in {list(headers)}.")
        keys = [normalize(row.get(column) or "") for row in reader]
    return [k for k in dict.fromkeys(keys) if k]


def build_allowlist(private_key: str, app: str, keys: list[str], plan: str = "pro", source: str = "") -> dict:
    body = {
        "v": 1,
        "app": app,
        "plan": plan,
        "source": source,
        "created": int(time.time()),
        "hashes": sorted({key_hash(app, k) for k in keys if normalize(k)}),
    }
    return {**body, "sig": sign(private_key, body)}


class Allowlist:
    def __init__(self, app: str, plan: str, hashes: set[str], source: str = ""):
        self.app = app
        self.plan = plan
        self.hashes = hashes
        self.source = source

    def __contains__(self, key: str) -> bool:
        return key_hash(self.app, key) in self.hashes

    def __len__(self) -> int:
        return len(self.hashes)

    @classmethod
    def load(cls, data: dict | str | Path, public_key: str, app: str) -> Allowlist:
        """Read and verify an allowlist. Raises ``ValueError`` if it was altered."""
        if not isinstance(data, dict):
            data = json.loads(Path(data).read_text(encoding="utf-8"))
        body = {k: v for k, v in data.items() if k != "sig"}
        if not check_signature(public_key, body, str(data.get("sig", ""))):
            raise ValueError("legacy allowlist signature doesn't match your public key (was it edited?)")
        if body.get("app") != app:
            raise ValueError(f"legacy allowlist is for '{body.get('app')}', not '{app}'")
        return cls(
            app, str(body.get("plan", "pro")), set(body.get("hashes", [])), str(body.get("source", ""))
        )
