import pytest

from llave.keys import (
    DAY,
    InvalidKey,
    b64d,
    b64e,
    decode_key,
    generate_keypair,
    issue_key,
    public_key_of,
    verify_key,
)

NOW = 1_800_000_000


@pytest.fixture(scope="module")
def pair():
    return generate_keypair()


def test_keypair_round_trip(pair):
    private, public = pair
    assert public_key_of(private) == public
    assert len(b64d(private)) == 32 and len(b64d(public)) == 32


def test_issue_and_verify(pair):
    private, public = pair
    key = issue_key(private, "haiku", "alice@example.com", plan="pro", days=30, features=["export"], now=NOW)
    assert key.startswith("LLAVE-")
    claims = verify_key(public, key, app="haiku", now=NOW + 10)
    assert claims.sub == "alice@example.com"
    assert claims.plan == "pro"
    assert claims.exp == NOW + 30 * DAY
    assert claims.features == ("export",)


def test_same_inputs_give_the_same_key(pair):
    private, _ = pair
    assert issue_key(private, "haiku", "a", now=NOW) == issue_key(private, "haiku", "a", now=NOW)


def test_lifetime_key_never_expires(pair):
    private, public = pair
    key = issue_key(private, "haiku", "a", now=NOW)
    assert verify_key(public, key, now=NOW + 100 * 365 * DAY).exp is None


def test_expired_key(pair):
    private, public = pair
    key = issue_key(private, "haiku", "a", days=1, now=NOW)
    with pytest.raises(InvalidKey) as err:
        verify_key(public, key, now=NOW + DAY)
    assert err.value.reason == "expired"


def test_key_from_another_seller_is_forged(pair):
    _, public = pair
    other_private, _ = generate_keypair()
    key = issue_key(other_private, "haiku", "a", now=NOW)
    with pytest.raises(InvalidKey) as err:
        verify_key(public, key)
    assert err.value.reason == "forged"


def test_edited_payload_is_forged(pair):
    private, public = pair
    key = issue_key(private, "haiku", "a", plan="basic", now=NOW)
    data, signature = decode_key(key)
    data["plan"] = "pro"
    import json

    tampered = "LLAVE-" + b64e(json.dumps(data).encode()) + "." + signature
    with pytest.raises(InvalidKey) as err:
        verify_key(public, tampered)
    assert err.value.reason == "forged"


def test_wrong_app(pair):
    private, public = pair
    key = issue_key(private, "haiku", "a", now=NOW)
    with pytest.raises(InvalidKey) as err:
        verify_key(public, key, app="other")
    assert err.value.reason == "wrong-app"


@pytest.mark.parametrize("bad", ["", "hello", "LLAVE-", "LLAVE-abc", "LLAVE-!!!.xyz"])
def test_malformed(pair, bad):
    _, public = pair
    with pytest.raises(InvalidKey) as err:
        verify_key(public, bad)
    assert err.value.reason == "malformed"


def test_whitespace_and_line_breaks_are_ignored(pair):
    private, public = pair
    key = issue_key(private, "haiku", "a", now=NOW)
    wrapped = "  " + key[:40] + "\n" + key[40:] + "\n"
    assert verify_key(public, wrapped).sub == "a"


def test_non_ascii_customer_name(pair):
    private, public = pair
    key = issue_key(private, "haiku", "José Ñuñez", now=NOW)
    assert verify_key(public, key).sub == "José Ñuñez"


def test_bad_key_material():
    with pytest.raises(ValueError):
        issue_key("short", "haiku", "a")
    with pytest.raises(ValueError):
        verify_key("short", "LLAVE-e30.abc")
