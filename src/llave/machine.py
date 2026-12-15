"""A stable, private fingerprint of this machine and a readable label for it.

The fingerprint is a hash: the raw machine ids never leave the computer.
It is salted with the app name, so two tools can't link the same user.
"""

from __future__ import annotations

import hashlib
import os
import platform
import uuid
from pathlib import Path

_MACHINE_ID_FILES = ("/etc/machine-id", "/var/lib/dbus/machine-id")


def _machine_id() -> str:
    for path in _MACHINE_ID_FILES:
        try:
            value = Path(path).read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if value:
            return value
    if platform.system() == "Windows":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as key:
                return str(winreg.QueryValueEx(key, "MachineGuid")[0])
        except OSError:
            pass
    return ""


def fingerprint(app: str) -> str:
    """32 hex characters that identify this machine for ``app``.

    ``LLAVE_FINGERPRINT`` overrides it (useful in tests and containers).
    """
    override = os.environ.get("LLAVE_FINGERPRINT")
    if override:
        return override
    parts = [app, platform.system(), platform.machine(), _machine_id(), f"{uuid.getnode():x}"]
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:32]


def label() -> str:
    """A name for this machine that the buyer will recognize in their portal."""
    name = platform.node() or "computer"
    return f"{name} ({platform.system() or 'unknown'})"[:100]
