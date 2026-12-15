import pytest

from llave import Gate, LicenseRequired, Offline, Rejected, Unavailable, generate_keypair, issue_key
from llave.providers.base import Grant, Provider
from llave.store import Store

DAY = 86400


class Clock:
    def __init__(self, now=1_800_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


class Scripted(Provider):
    """A provider whose answers the test controls."""

    name = "scripted"

    def __init__(self):
        super().__init__(transport=lambda *a: (200, {}))
        self.validate_answer = Grant(plan="pro", activation_id="a1")
        self.validations = 0
        self.deactivated = []

    def activate(self, key, label, fingerprint):
        if key == "BAD":
            raise Rejected("not-found", "nope")
        return Grant(plan="pro", customer="ana", activation_id="a1")

    def validate(self, key, activation_id, fingerprint):
        self.validations += 1
        if isinstance(self.validate_answer, Exception):
            raise self.validate_answer
        return self.validate_answer

    def deactivate(self, key, activation_id):
        self.deactivated.append((key, activation_id))


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def provider():
    return Scripted()


@pytest.fixture
def gate(tmp_path, provider, clock):
    return make_gate(tmp_path, provider, clock)


def make_gate(tmp_path, provider, clock, **kwargs):
    return Gate(
        "haiku",
        provider,
        buy_url="https://buy.example/haiku",
        plans={"pro": ["export", "batch"]},
        store=Store("haiku", "fp", tmp_path),
        fingerprint="fp",
        label="test pc",
        clock=clock,
        **kwargs,
    )


def test_no_license_means_free_mode(gate):
    assert gate.license is None
    assert not gate.has()
    assert not gate.has("export")


def test_activate_unlocks_plan_features(gate):
    lic = gate.activate("  KEY-123456  ")
    assert lic.plan == "pro" and lic.customer == "ana"
    assert gate.has() and gate.has("pro") and gate.has("export") and not gate.has("enterprise")
    assert lic.key_hint == "...123456"


def test_license_survives_a_new_run(tmp_path, provider, clock, gate):
    gate.activate("KEY-1")
    again = make_gate(tmp_path, provider, clock)
    assert again.has("batch")
    assert provider.validations == 0  # not due yet


def test_recheck_after_a_day(gate, provider, clock):
    gate.activate("KEY-1")
    clock.now += DAY
    assert gate.status() is not None
    assert provider.validations == 1


def test_revoked_license_is_forgotten(gate, provider, clock):
    gate.activate("KEY-1")
    provider.validate_answer = Rejected("revoked", "refunded")
    clock.now += DAY
    assert gate.status() is None
    assert gate.last_error == "refunded"
    assert gate.store.load() is None


def test_offline_grace_period(gate, provider, clock):
    gate.activate("KEY-1")
    provider.validate_answer = Unavailable("no internet")
    clock.now += 3 * DAY
    lic = gate.status()
    assert lic is not None and lic.offline
    clock.now += 5 * DAY  # 8 days without a good answer
    assert gate.status() is None
    assert "Connect to the internet" in gate.last_error
    assert gate.store.load() is not None  # kept: it works again once online
    provider.validate_answer = Grant(plan="pro", activation_id="a1")
    lic = gate.status()
    assert lic is not None and not lic.offline


def test_clock_moved_backwards_forces_a_check(gate, provider, clock):
    gate.activate("KEY-1")
    clock.now -= 10 * DAY
    gate.status()
    assert provider.validations == 1


def test_expired_license_is_rechecked_even_if_not_due(gate, provider, clock):
    provider.validate_answer = Rejected("expired", "expired")
    gate.activate("KEY-1")
    record = gate.store.load()
    record["expires_at"] = clock.now + 60
    gate.store.save(record)
    clock.now += 120
    assert gate.status() is None
    assert provider.validations == 1


def test_switching_provider_ignores_the_old_record(tmp_path, gate, clock):
    gate.activate("KEY-1")
    _, public = generate_keypair()
    other = make_gate(tmp_path, Offline(public, "haiku"), clock)
    assert other.license is None


def test_require_and_message(gate):
    with pytest.raises(LicenseRequired) as err:
        gate.require("export")
    message = str(err.value)
    assert "'export' is part of the paid version of haiku" in message
    assert "https://buy.example/haiku" in message
    assert "haiku license activate <your-key>" in message


def test_requires_decorator(gate):
    @gate.requires("export")
    def export():
        return "done"

    with pytest.raises(SystemExit):
        export()
    gate.activate("KEY-1")
    assert export() == "done"


def test_deactivate_frees_the_seat(gate, provider):
    assert gate.deactivate() is False
    gate.activate("KEY-1")
    assert gate.deactivate() is True
    assert provider.deactivated == [("KEY-1", "a1")]
    assert gate.license is None


def test_empty_key_is_rejected(gate):
    with pytest.raises(Rejected):
        gate.activate("   ")


def test_run_cli(gate, capsys):
    assert gate.run_cli(["status"]) == 1
    assert "free mode" in capsys.readouterr().out
    assert gate.run_cli(["activate"]) == 2
    assert gate.run_cli(["activate", "BAD"]) == 1
    assert "Activation failed: nope" in capsys.readouterr().out
    assert gate.run_cli(["activate", "KEY-1"]) == 0
    assert "Activated haiku (pro) for ana. It never expires." in capsys.readouterr().out
    assert gate.run_cli([]) == 0
    out = capsys.readouterr().out
    assert "pro license (scripted)" in out and "Unlocks: export, batch" in out
    assert gate.run_cli(["deactivate"]) == 0
    assert "License removed" in capsys.readouterr().out
    assert gate.run_cli(["nonsense"]) == 2


def test_provider_label():
    from llave.gate import provider_label

    assert provider_label("offline") == "signed key"
    assert provider_label("anyof:polar+offline") == "Polar or signed key"
    assert provider_label("custom") == "custom"


def test_run_cli_reports_offline(gate, provider, clock, capsys):
    gate.activate("KEY-1")
    provider.validate_answer = Unavailable("down")
    assert gate.run_cli(["status", "--refresh"]) == 0
    assert "Working offline" in capsys.readouterr().out


def test_offline_provider_end_to_end(tmp_path, clock):
    private, public = generate_keypair()
    gate = make_gate(tmp_path, Offline(public, "haiku"), clock)
    key = issue_key(private, "haiku", "ana@example.com", plan="pro", days=30, now=clock.now)
    lic = gate.activate(key)
    assert lic.has("export")
    assert lic.expires_text().startswith("expires 2027-")
    clock.now += 31 * DAY
    assert gate.status() is None
    assert "expired" in gate.last_error
