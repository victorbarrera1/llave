"""The smallest HTTP client that works: urllib, JSON in and out, no dependencies.

Every provider takes a ``transport`` so tests (and you) can swap the network
for a function. A transport receives ``(method, url, headers, body)`` and
returns ``(status, parsed_json_or_None)``.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable

from . import __version__

Transport = Callable[[str, str, dict, "bytes | None"], "tuple[int, dict | None]"]
USER_AGENT = f"llave/{__version__} (+https://github.com/victorbarrera1/llave)"
TIMEOUT = 10


class Unavailable(Exception):
    """The license service couldn't be reached or failed on its side."""


def _parse(raw: bytes) -> dict | None:
    if not raw:
        return None
    try:
        data = json.loads(raw.decode("utf-8"))
    except ValueError:
        return None
    return data if isinstance(data, dict) else {"data": data}


def urllib_transport(method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, dict | None]:
    request = urllib.request.Request(
        url, data=body, method=method, headers={"User-Agent": USER_AGENT, **headers}
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return response.status, _parse(response.read())
    except urllib.error.HTTPError as err:
        return err.code, _parse(err.read())
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        raise Unavailable(f"couldn't reach {urllib.parse.urlsplit(url).netloc}: {err}") from err


def call(
    transport: Transport,
    method: str,
    url: str,
    *,
    json_body: dict | None = None,
    form: dict | None = None,
    headers: dict | None = None,
) -> tuple[int, dict]:
    """Send a request and turn server failures into :class:`Unavailable`."""
    all_headers = {"Accept": "application/json", **(headers or {})}
    body = None
    if json_body is not None:
        body = json.dumps(json_body).encode("utf-8")
        all_headers["Content-Type"] = "application/json"
    elif form is not None:
        body = urllib.parse.urlencode(form).encode("utf-8")
        all_headers["Content-Type"] = "application/x-www-form-urlencoded"
    status, data = transport(method, url, all_headers, body)
    if status >= 500 or status == 429:
        raise Unavailable(f"{urllib.parse.urlsplit(url).netloc} answered {status}, try again later")
    return status, data or {}
