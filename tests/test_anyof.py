import pytest
from fakes import FakeTransport

from llave import AnyOf, Offline, Polar, Rejected, Unavailable, generate_keypair, issue_key
from llave.legacy import build_allowlist

FP = "f" * 32
ORG = "00000000-0000-4000-8000-000000000000"


@pytest.fixture(scope="module")
def pair():
    return generate_keypair()


def test_first_provider_that_accepts_wins(pair):
    private, public = pair
    legacy = build_allowlist(private, "haiku", ["LS-OLD-1"])
    fake = FakeTransport(
        (404, {"detail": "Not found"}),  # Polar doesn't know the old key
        (200, {"id": "act-9", "license_key": {"status": "granted"}}),  # ...but knows the new one
        (204, None),
    )
    both = AnyOf(Polar(ORG, transport=fake), Offline(public, "haiku", legacy=legacy))
    assert both.name == "anyof:polar+offline"

    old = both.activate("LS-OLD-1", "pc", FP)
    assert old.activation_id == "1:legacy"
    assert both.validate("LS-OLD-1", old.activation_id, FP).activation_id == "1:legacy"

    new = both.activate("POLAR-KEY", "pc", FP)
    assert new.activation_id == "0:act-9"
    both.deactivate("POLAR-KEY", new.activation_id)
    assert fake.last["body"]["activation_id"] == "act-9"


def test_most_useful_rejection_is_shown(pair):
    _, public = pair
    fake = FakeTransport((403, {"detail": "activation limit reached"}))
    both = AnyOf(Polar(ORG, transport=fake), Offline(public, "haiku"))
    with pytest.raises(Rejected) as err:
        both.activate("POLAR-KEY", "pc", FP)
    assert err.value.reason == "limit"


def test_one_provider_down_doesnt_block_the_others(pair):
    private, public = pair
    legacy = build_allowlist(private, "haiku", ["LS-OLD-1"])
    fake = FakeTransport((503, None), (503, None))
    both = AnyOf(Polar(ORG, transport=fake), Offline(public, "haiku", legacy=legacy))
    assert both.activate("LS-OLD-1", "pc", FP).activation_id == "1:legacy"
    with pytest.raises(Unavailable):
        both.activate("MAYBE-A-POLAR-KEY", "pc", FP)


def test_unknown_activation_id(pair):
    private, public = pair
    both = AnyOf(Offline(public, "haiku"))
    key = issue_key(private, "haiku", "a")
    with pytest.raises(Rejected):
        both.validate(key, "7:x", FP)
    with pytest.raises(Rejected):
        both.validate(key, "offline", FP)
    with pytest.raises(ValueError):
        AnyOf()
