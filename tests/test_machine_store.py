import json

from llave import machine
from llave.store import Store, config_dir


def test_fingerprint_is_stable_and_salted_by_app(monkeypatch):
    monkeypatch.delenv("LLAVE_FINGERPRINT", raising=False)
    a = machine.fingerprint("haiku")
    assert a == machine.fingerprint("haiku")
    assert len(a) == 32 and int(a, 16) >= 0
    assert a != machine.fingerprint("other-tool")


def test_fingerprint_ignores_a_random_mac(monkeypatch):
    # No readable MAC: uuid.getnode() makes up a new one (multicast bit set) on every run.
    monkeypatch.delenv("LLAVE_FINGERPRINT", raising=False)
    monkeypatch.setattr(machine.uuid, "getnode", lambda: 0x010000000001)
    a = machine.fingerprint("haiku")
    monkeypatch.setattr(machine.uuid, "getnode", lambda: 0x030000000002)
    assert machine.fingerprint("haiku") == a


def test_fingerprint_uses_a_real_mac(monkeypatch):
    monkeypatch.delenv("LLAVE_FINGERPRINT", raising=False)
    monkeypatch.setattr(machine.uuid, "getnode", lambda: 0x020000000001)
    a = machine.fingerprint("haiku")
    monkeypatch.setattr(machine.uuid, "getnode", lambda: 0x020000000002)
    assert machine.fingerprint("haiku") != a


def test_fingerprint_override(monkeypatch):
    monkeypatch.setenv("LLAVE_FINGERPRINT", "fixed")
    assert machine.fingerprint("haiku") == "fixed"


def test_label_is_short_text():
    assert 0 < len(machine.label()) <= 100


def test_config_dir_override(monkeypatch, tmp_path):
    monkeypatch.setenv("LLAVE_HOME", str(tmp_path))
    assert config_dir() == tmp_path


def test_save_and_load(tmp_path):
    store = Store("haiku", "fp1", tmp_path)
    assert store.load() is None
    store.save({"key": "LLAVE-x", "plan": "pro", "name": "José"})
    assert store.load() == {"key": "LLAVE-x", "plan": "pro", "name": "José"}
    store.clear()
    assert store.load() is None
    store.clear()  # clearing twice is fine


def test_edited_file_is_rejected(tmp_path):
    store = Store("haiku", "fp1", tmp_path)
    store.save({"plan": "basic"})
    raw = json.loads(store.path.read_text(encoding="utf-8"))
    raw["data"]["plan"] = "pro"
    store.path.write_text(json.dumps(raw), encoding="utf-8")
    assert store.load() is None


def test_file_copied_to_another_machine_is_rejected(tmp_path):
    Store("haiku", "fp1", tmp_path).save({"plan": "pro"})
    assert Store("haiku", "fp2", tmp_path).load() is None


def test_garbage_file_is_ignored(tmp_path):
    store = Store("haiku", "fp1", tmp_path)
    tmp_path.mkdir(exist_ok=True)
    store.path.write_text("not json", encoding="utf-8")
    assert store.load() is None
    store.path.write_text("[1, 2]", encoding="utf-8")
    assert store.load() is None


def test_unsafe_app_name_becomes_a_safe_file_name(tmp_path):
    store = Store("../evil/app name", "fp", tmp_path)
    assert store.path.parent == tmp_path
