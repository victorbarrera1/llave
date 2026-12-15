import json
import threading
import urllib.error
import urllib.request

import pytest
from fakes import FakeTransport

from llave.claim import ClaimError, StripeClaims
from llave.http import Unavailable
from llave.keys import generate_keypair, verify_key

SESSION = "cs_test_a1B2c3D4e5F6g7H8i9J0"


@pytest.fixture(scope="module")
def pair():
    return generate_keypair()


def paid(**extra):
    return 200, {
        "id": SESSION,
        "status": "complete",
        "payment_status": "paid",
        "payment_link": "plink_123",
        "created": 1_800_000_000,
        "customer_details": {"email": "ana@example.com"},
        **extra,
    }


def claims_with(pair, *answers, **kwargs):
    fake = FakeTransport(*answers)
    return StripeClaims("sk_test_123", pair[0], "haiku", transport=fake, **kwargs), fake


def test_paid_session_gets_a_valid_key(pair):
    claims, fake = claims_with(pair, paid(), paid(), days=365)
    result = claims.claim(SESSION)
    assert fake.last["url"] == f"https://api.stripe.com/v1/checkout/sessions/{SESSION}"
    assert fake.last["headers"]["Authorization"] == "Bearer sk_test_123"
    data = verify_key(pair[1], result["key"], app="haiku", now=1_800_000_100)
    assert data.sub == "ana@example.com"
    assert data.exp == 1_800_000_000 + 365 * 86400
    assert claims.claim(SESSION)["key"] == result["key"]  # same key every time, no database


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (paid(payment_status="unpaid"), "unpaid"),
        (paid(status="open"), "unpaid"),
        ((404, {"error": {"message": "No such checkout.session"}}), "unknown"),
        ((401, {"error": {"message": "Invalid API Key"}}), "stripe"),
        (paid(payment_link="plink_other"), "other-product"),
    ],
)
def test_refusals(pair, answer, reason):
    claims, _ = claims_with(pair, answer, payment_links={"plink_123"})
    with pytest.raises(ClaimError) as err:
        claims.claim(SESSION)
    assert err.value.reason == reason


@pytest.mark.parametrize(
    "session_id", ["", "cs_test_", "pi_123", "cs_test_abc/../../v1/charges", "cs_test_" + "a" * 300]
)
def test_bad_session_ids_never_reach_stripe(pair, session_id):
    claims, fake = claims_with(pair)
    with pytest.raises(ClaimError) as err:
        claims.claim(session_id)
    assert err.value.reason == "bad-session"
    assert fake.requests == []


def test_stripe_down(pair):
    claims, _ = claims_with(pair, Unavailable("timeout"))
    with pytest.raises(ClaimError) as err:
        claims.claim(SESSION)
    assert err.value.status == 503


def test_needs_a_stripe_key(pair):
    with pytest.raises(ValueError):
        StripeClaims("pk_test_123", pair[0], "haiku")


def test_page_escapes_html(pair):
    claims, _ = claims_with(pair, paid(customer_details={"email": "<script>x</script>"}))
    page = claims.page(claims.claim(SESSION))
    assert "<script>x" not in page and "&lt;script&gt;" in page
    assert "Test mode" in page


def test_http_server(pair):
    claims, _ = claims_with(pair, paid(), paid(payment_status="unpaid"))
    server = claims.server(port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with urllib.request.urlopen(f"{base}/claim?session_id={SESSION}") as response:
            page = response.read().decode("utf-8")
        assert "Thanks for buying haiku" in page and "LLAVE-" in page
        with pytest.raises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(f"{base}/claim.json?session_id={SESSION}")
        assert err.value.code == 402
        assert json.loads(err.value.read())["error"] == "unpaid"
        with urllib.request.urlopen(f"{base}/health") as response:
            assert json.loads(response.read()) == {"ok": True}
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(f"{base}/nope")
    finally:
        server.shutdown()
        server.server_close()
