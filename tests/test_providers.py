import pytest
from fakes import FakeTransport

from llave.http import Unavailable, call
from llave.keys import generate_keypair, issue_key
from llave.providers import Gumroad, LemonSqueezy, Offline, Polar, Rejected
from llave.providers.base import parse_time

FP = "f" * 32
ORG = "00000000-0000-4000-8000-000000000000"


# --- shared pieces -----------------------------------------------------------


def test_parse_time():
    assert parse_time(None) is None
    assert parse_time("") is None
    assert parse_time(1700000000) == 1700000000.0
    assert parse_time("2027-03-31T00:00:00.000000Z") == parse_time("2027-03-31T00:00:00+00:00")
    assert parse_time("2027-03-31T00:00:00") == parse_time("2027-03-31T00:00:00Z")


def test_server_errors_mean_unavailable_not_rejected():
    for status in (500, 503, 429):
        with pytest.raises(Unavailable):
            call(FakeTransport((status, None)), "GET", "https://x.test/a")


def test_call_sends_form_and_json():
    fake = FakeTransport((200, {"ok": True}), (200, None))
    assert call(fake, "POST", "https://x.test", form={"a": "1"}) == (200, {"ok": True})
    assert fake.last["headers"]["Content-Type"] == "application/x-www-form-urlencoded"
    assert call(fake, "POST", "https://x.test", json_body={"a": 1}) == (200, {})
    assert fake.last["body"] == {"a": 1}


# --- offline -----------------------------------------------------------------


def test_offline_accepts_its_own_keys_and_rejects_others():
    private, public = generate_keypair()
    provider = Offline(public, "haiku")
    grant = provider.activate(issue_key(private, "haiku", "ana", plan="team", features=["x"]), "pc", FP)
    assert (grant.plan, grant.customer, grant.features) == ("team", "ana", ("x",))
    with pytest.raises(Rejected) as err:
        provider.validate(issue_key(private, "other", "ana"), "offline", FP)
    assert err.value.reason == "wrong-app"
    with pytest.raises(Rejected) as err:
        provider.activate("ABCD-1234", "pc", FP)
    assert err.value.reason == "malformed"


# --- Polar -------------------------------------------------------------------


def polar_key(**extra):
    return {
        "status": "granted",
        "expires_at": None,
        "benefit_id": "ben-1",
        "customer": {"email": "ana@example.com"},
        **extra,
    }


def test_polar_activate_ties_the_key_to_this_machine():
    fake = FakeTransport((200, {"id": "act-1", "license_key": polar_key()}))
    grant = Polar(ORG, transport=fake).activate("K-1", "Ana's laptop", FP)
    assert grant.activation_id == "act-1"
    assert grant.customer == "ana@example.com"
    assert fake.last["url"] == "https://api.polar.sh/v1/customer-portal/license-keys/activate"
    assert fake.last["body"] == {
        "key": "K-1",
        "organization_id": ORG,
        "label": "Ana's laptop",
        "conditions": {"machine": FP},
    }


def test_polar_sandbox_and_benefit_plans():
    fake = FakeTransport((200, {"id": "a", "license_key": polar_key(benefit_id="ben-team")}))
    grant = Polar(ORG, sandbox=True, benefit_plans={"ben-team": "team"}, transport=fake).activate(
        "K", "pc", FP
    )
    assert grant.plan == "team"
    assert fake.last["url"].startswith("https://sandbox-api.polar.sh/")


@pytest.mark.parametrize(
    ("status", "data", "reason"),
    [
        (404, {"detail": "Not found"}, "not-found"),
        (403, {"detail": "License key has no more activations (limit reached)"}, "limit"),
        (403, {"detail": "License key is revoked"}, "not-permitted"),
        (422, {"detail": [{"msg": "field required"}]}, "error"),
        (200, {"id": "a", "license_key": polar_key(status="revoked")}, "revoked"),
        (200, {"id": "a", "license_key": polar_key(expires_at="2000-01-01T00:00:00Z")}, "expired"),
    ],
)
def test_polar_activate_rejections(status, data, reason):
    with pytest.raises(Rejected) as err:
        Polar(ORG, transport=FakeTransport((status, data))).activate("K", "pc", FP)
    assert err.value.reason == reason


def test_polar_validate_and_deactivate():
    fake = FakeTransport((200, polar_key(expires_at="2999-01-01T00:00:00Z")), (404, {}), (204, None))
    polar = Polar(ORG, transport=fake)
    assert polar.validate("K", "act-1", FP).expires_at == parse_time("2999-01-01T00:00:00Z")
    assert fake.last["body"]["activation_id"] == "act-1"
    assert fake.last["body"]["conditions"] == {"machine": FP}
    with pytest.raises(Rejected):
        polar.validate("K", "act-1", FP)
    polar.deactivate("K", "act-1")
    assert fake.last["url"].endswith("/deactivate")


def test_polar_network_failure_is_unavailable():
    with pytest.raises(Unavailable):
        Polar(ORG, transport=FakeTransport((502, None))).validate("K", "a", FP)


# --- Gumroad -----------------------------------------------------------------


def gumroad_ok(uses=1, **purchase):
    return 200, {"success": True, "uses": uses, "purchase": {"email": "ana@example.com", **purchase}}


def test_gumroad_activate_counts_and_validate_does_not():
    fake = FakeTransport(gumroad_ok(), gumroad_ok())
    gumroad = Gumroad("prod-123", transport=fake)
    assert gumroad.activate("G-1", "pc", FP).customer == "ana@example.com"
    assert fake.last["body"] == {
        "product_id": "prod-123",
        "license_key": "G-1",
        "increment_uses_count": "true",
    }
    gumroad.validate("G-1", "gumroad", FP)
    assert fake.last["body"]["increment_uses_count"] == "false"


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        ((404, {"success": False, "message": "That license does not exist."}), "not-found"),
        (gumroad_ok(refunded=True), "refunded"),
        (gumroad_ok(chargebacked=True), "chargebacked"),
        (gumroad_ok(disputed=True), "disputed"),
        (gumroad_ok(subscription_ended_at="2026-01-01T00:00:00Z"), "subscription"),
        (gumroad_ok(subscription_failed_at="2026-01-01T00:00:00Z"), "subscription"),
        (gumroad_ok(uses=4), "limit"),
    ],
)
def test_gumroad_rejections(answer, reason):
    with pytest.raises(Rejected) as err:
        Gumroad("prod-123", max_uses=3, transport=FakeTransport(answer)).activate("G", "pc", FP)
    assert err.value.reason == reason


def test_gumroad_cancelled_subscription_still_works_until_it_ends():
    answer = gumroad_ok(subscription_cancelled_at="2026-01-01T00:00:00Z")
    assert Gumroad("p", transport=FakeTransport(answer)).validate("G", "gumroad", FP).plan == "pro"


# --- Lemon Squeezy -----------------------------------------------------------


def ls_body(product_id=42, store_id=7, status="active", expires_at=None, **top):
    return {
        "license_key": {"status": status, "expires_at": expires_at},
        "instance": {"id": "inst-1"},
        "meta": {"product_id": product_id, "store_id": store_id, "customer_email": "ana@example.com"},
        **top,
    }


def test_lemonsqueezy_activate_validate_deactivate():
    fake = FakeTransport(
        (200, ls_body(activated=True)),
        (200, ls_body(valid=True)),
        (200, {"deactivated": True}),
    )
    ls = LemonSqueezy(42, store_id=7, transport=fake)
    grant = ls.activate("L-1", "pc", FP)
    assert grant.activation_id == "inst-1"
    assert fake.last["body"] == {"license_key": "L-1", "instance_name": "pc"}
    ls.validate("L-1", "inst-1", FP)
    assert fake.last["body"] == {"license_key": "L-1", "instance_id": "inst-1"}
    ls.deactivate("L-1", "inst-1")
    assert fake.last["url"].endswith("/deactivate")


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        ((404, {"error": "license_key not found."}), "not-found"),
        ((400, {"activated": False, "error": "This license key has reached the activation limit."}), "limit"),
        ((200, ls_body(product_id=99, activated=True)), "wrong-product"),
        ((200, ls_body(store_id=8, activated=True)), "wrong-product"),
        ((200, ls_body(status="disabled", activated=True)), "disabled"),
        ((200, ls_body(expires_at="2001-01-01T00:00:00.000000Z", activated=True)), "expired"),
    ],
)
def test_lemonsqueezy_rejections(answer, reason):
    with pytest.raises(Rejected) as err:
        LemonSqueezy(42, store_id=7, transport=FakeTransport(answer)).activate("L", "pc", FP)
    assert err.value.reason == reason


def test_lemonsqueezy_invalid_on_validate():
    fake = FakeTransport((200, {"valid": False, "error": "This license key is expired."}))
    with pytest.raises(Rejected):
        LemonSqueezy(42, transport=fake).validate("L", "inst", FP)
