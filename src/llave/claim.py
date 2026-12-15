"""Hand out a license key on the thank-you page of a Stripe Payment Link.

Stripe's checkout doesn't create license keys. This tiny server does:

1. In your Payment Link, set "After payment" to redirect to
   ``https://your-server/claim?session_id={CHECKOUT_SESSION_ID}``.
2. The buyer lands here. The server asks Stripe whether that checkout session
   was paid and, if so, shows a key signed with your llave private key.

Keys are deterministic (same session, same key), so there is no database:
reloading the page or coming back later shows the same key. Use a Stripe
*restricted* key with read access to Checkout Sessions only.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .http import Transport, Unavailable, call, urllib_transport
from .keys import issue_key

STRIPE = "https://api.stripe.com/v1/checkout/sessions/"
_SESSION_ID = re.compile(r"^cs_(test|live)_[A-Za-z0-9]{10,250}$")


class ClaimError(Exception):
    def __init__(self, reason: str, message: str, status: int = 400):
        super().__init__(message)
        self.reason = reason
        self.status = status


class StripeClaims:
    def __init__(
        self,
        secret_key: str,
        private_key: str,
        app: str,
        *,
        plan: str = "pro",
        days: float | None = None,
        features: tuple[str, ...] = (),
        payment_links: set[str] | None = None,
        activate_hint: str | None = None,
        transport: Transport | None = None,
    ):
        if not secret_key.startswith(("sk_", "rk_")):
            raise ValueError("expected a Stripe secret or restricted key (sk_... or rk_...)")
        self.secret_key = secret_key
        self.private_key = private_key
        self.app = app
        self.plan = plan
        self.days = days
        self.features = tuple(features)
        self.payment_links = set(payment_links or ())
        self.activate_hint = activate_hint or f"{app} license activate <your-key>"
        self.transport = transport or urllib_transport

    @property
    def test_mode(self) -> bool:
        return "_test_" in self.secret_key

    def claim(self, session_id: str) -> dict:
        """Return ``{"key", "customer", "plan"}`` for a paid checkout session."""
        session_id = (session_id or "").strip()
        if not _SESSION_ID.match(session_id):
            raise ClaimError(
                "bad-session", "That link is incomplete. Open it again from your payment receipt."
            )
        try:
            status, session = call(
                self.transport,
                "GET",
                STRIPE + urllib.parse.quote(session_id),
                headers={"Authorization": f"Bearer {self.secret_key}"},
            )
        except Unavailable as err:
            raise ClaimError(
                "unavailable", "Stripe can't be reached right now. Reload in a minute.", 503
            ) from err
        if status == 404:
            raise ClaimError("unknown", "We couldn't find that purchase.", 404)
        if status != 200:
            raise ClaimError(
                "stripe", "Stripe refused the request. The seller should check the server key.", 502
            )
        if session.get("status") != "complete" or session.get("payment_status") not in (
            "paid",
            "no_payment_required",
        ):
            raise ClaimError("unpaid", "This payment isn't complete yet. Reload this page in a minute.", 402)
        if self.payment_links and session.get("payment_link") not in self.payment_links:
            raise ClaimError("other-product", "This purchase was for a different product.", 403)
        customer = (session.get("customer_details") or {}).get("email") or session_id
        kid = hashlib.sha256(session_id.encode()).hexdigest()[:10]
        key = issue_key(
            self.private_key,
            self.app,
            customer,
            plan=self.plan,
            days=self.days,
            features=self.features,
            now=int(session.get("created") or 0),
            kid=kid,
        )
        return {"key": key, "customer": customer, "plan": self.plan}

    # -- web ------------------------------------------------------------------

    def page(self, result: dict | None = None, error: ClaimError | None = None) -> str:
        app = html.escape(self.app)
        if error is not None:
            body = f"<h1>Almost there</h1><p>{html.escape(str(error))}</p>"
        else:
            key = html.escape(result["key"])
            hint = html.escape(self.activate_hint)
            body = (
                f"<h1>Thanks for buying {app}!</h1>"
                f"<p>Your license key for <b>{html.escape(result['customer'])}</b>:</p>"
                f'<textarea id="k" readonly rows="4">{key}</textarea>'
                "<p><button onclick=\"navigator.clipboard.writeText(document.getElementById('k').value);"
                "this.textContent='Copied'\">Copy key</button></p>"
                f"<p>Then run <code>{hint}</code>. Bookmark this page: it always shows the same key.</p>"
            )
        banner = '<p class="t">Test mode: no real money was charged.</p>' if self.test_mode else ""
        return (
            "<!doctype html><html lang=en><meta charset=utf-8>"
            '<meta name=viewport content="width=device-width,initial-scale=1">'
            f"<title>{app} license</title><style>body{{font:16px system-ui;max-width:40rem;margin:3rem auto;"
            "padding:0 1rem}textarea{width:100%;font:13px monospace}.t{color:#a15c00}</style>"
            f"{banner}{body}</html>"
        )

    def handler(self):
        claims = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "llave-claim"

            def _send(self, status: int, content_type: str, text: str) -> None:
                data = text.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:  # noqa: N802
                url = urllib.parse.urlsplit(self.path)
                if url.path == "/health":
                    return self._send(200, "application/json", '{"ok":true}')
                if url.path not in ("/claim", "/claim.json"):
                    return self._send(404, "text/plain; charset=utf-8", "not found")
                session_id = urllib.parse.parse_qs(url.query).get("session_id", [""])[0]
                as_json = url.path.endswith(".json")
                try:
                    result = claims.claim(session_id)
                except ClaimError as err:
                    if as_json:
                        payload = json.dumps({"error": err.reason, "message": str(err)})
                        return self._send(err.status, "application/json", payload)
                    return self._send(err.status, "text/html; charset=utf-8", claims.page(error=err))
                if as_json:
                    return self._send(200, "application/json", json.dumps(result))
                return self._send(200, "text/html; charset=utf-8", claims.page(result))

            def log_message(self, format, *args):  # noqa: A002
                # Never log query strings: they carry session ids.
                print(f"{self.address_string()} {self.command} {urllib.parse.urlsplit(self.path).path}")

        return Handler

    def server(self, host: str = "127.0.0.1", port: int = 8000) -> ThreadingHTTPServer:
        return ThreadingHTTPServer((host, port), self.handler())
