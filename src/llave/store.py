"""Where an activated license lives on the buyer's computer.

The file is JSON with an HMAC tied to this machine's fingerprint. Copying it
to another computer or editing it by hand makes it invalid. It is a speed bump,
not a vault: whoever controls the machine can patch the program itself.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import sys
from pathlib import Path


def config_dir() -> Path:
    """Per-user folder for llave files. ``LLAVE_HOME`` overrides it."""
    override = os.environ.get("LLAVE_HOME")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "llave"


def _safe(app: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in app) or "app"


def _mac(secret: str, payload: dict) -> str:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


class Store:
    def __init__(self, app: str, fingerprint: str, directory: Path | None = None):
        self.app = app
        self.fingerprint = fingerprint
        self.directory = Path(directory) if directory else config_dir()

    @property
    def path(self) -> Path:
        return self.directory / f"{_safe(self.app)}.license.json"

    def load(self) -> dict | None:
        """The saved record, or ``None`` if missing, edited or from another machine."""
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(raw, dict) or not isinstance(raw.get("data"), dict):
            return None
        if not hmac.compare_digest(str(raw.get("mac", "")), _mac(self.fingerprint, raw["data"])):
            return None
        return raw["data"]

    def save(self, data: dict) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        record = {"data": data, "mac": _mac(self.fingerprint, data)}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    def clear(self) -> None:
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass
