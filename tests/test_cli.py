import importlib.util
import io
import json
import sys

import pytest

from llave import __version__
from llave.cli import main
from llave.keys import public_key_of, verify_key


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("LLAVE_PRIVATE_KEY", raising=False)
    monkeypatch.setenv("LLAVE_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("LLAVE_FINGERPRINT", "test-machine")
    return tmp_path


def run(capsys, *argv):
    code = main(list(argv))
    return code, capsys.readouterr().out


def test_version(capsys):
    with pytest.raises(SystemExit) as exit_:
        main(["--version"])
    assert exit_.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_init_then_issue_then_activate(project, capsys):
    (project / ".gitignore").write_text("dist/", encoding="utf-8")
    code, out = run(capsys, "init", "ai-captioner")
    assert code == 0
    assert "Created llave-private.key" in out
    assert (project / ".gitignore").read_text(encoding="utf-8") == "dist/\nllave-private.key\n"
    module_path = project / "ai_captioner_license.py"
    assert module_path.exists()

    code, key = run(
        capsys, "issue", "--app", "ai-captioner", "--to", "José <jose@example.com>", "--days", "30"
    )
    key = key.strip()
    assert code == 0 and key.startswith("LLAVE-")

    spec = importlib.util.spec_from_file_location("ai_captioner_license", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert not module.gate.has("pro")
    with pytest.raises(SystemExit) as exit_:
        module.handle_license_command(["license", "activate", key])
    assert exit_.value.code == 0
    assert "Activated ai-captioner (pro) for José <jose@example.com>" in capsys.readouterr().out
    module.handle_license_command(["caption", "photo.jpg"])  # not a license command: returns


def test_init_keeps_an_existing_private_key(project, capsys):
    run(capsys, "init", "tool")
    private = (project / "llave-private.key").read_text(encoding="utf-8")
    with pytest.raises(SystemExit):
        main(["init", "tool"])  # module exists
    code, out = run(capsys, "init", "tool", "--force")
    assert code == 0 and "Using the existing private key" in out
    assert (project / "llave-private.key").read_text(encoding="utf-8") == private
    assert (project / ".gitignore").read_text(encoding="utf-8").count("llave-private.key") == 1


def test_keygen_refuses_to_overwrite(project, capsys):
    code, out = run(capsys, "keygen")
    assert code == 0 and "Public key" in out
    with pytest.raises(SystemExit, match="already exists"):
        main(["keygen"])


def test_issue_needs_a_private_key(project):
    with pytest.raises(SystemExit, match="no private key"):
        main(["issue", "--app", "a", "--to", "b"])


def test_issue_with_env_key_and_inspect(project, capsys, monkeypatch):
    run(capsys, "keygen", "--out", "k.txt")
    private = (project / "k.txt").read_text(encoding="utf-8").strip()
    monkeypatch.setenv("LLAVE_PRIVATE_KEY", private)
    code, out = run(
        capsys, "issue", "--app", "haiku", "--to", "ana", "--plan", "team", "--feature", "x", "--json"
    )
    data = json.loads(out)
    assert verify_key(public_key_of(private), data["key"], app="haiku").features == ("x",)

    code, out = run(capsys, "inspect", data["key"])
    assert code == 0 and "plan:     team" in out and "not checked" in out
    code, out = run(capsys, "inspect", data["key"], "--public-key", public_key_of(private), "--app", "haiku")
    assert code == 0 and "signature: valid" in out
    code, out = run(capsys, "inspect", data["key"], "--public-key", public_key_of(private), "--app", "other")
    assert code == 1 and "INVALID" in out
    code, out = run(capsys, "inspect", "nope")
    assert code == 1


def test_legacy(project, capsys):
    run(capsys, "keygen")
    (project / "ls.csv").write_text("Key,Status\nOLD-1,active\nOLD-2,active\n", encoding="utf-8")
    code, out = run(capsys, "legacy", "ls.csv", "--app", "haiku", "--source", "lemonsqueezy")
    assert code == 0 and "Saved 2 keys" in out
    data = json.loads((project / "legacy.json").read_text(encoding="utf-8"))
    assert data["source"] == "lemonsqueezy" and "OLD-1" not in json.dumps(data)
    (project / "empty.csv").write_text("Key\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="no keys"):
        main(["legacy", "empty.csv", "--app", "haiku"])
    with pytest.raises(SystemExit, match="error"):
        main(["legacy", "missing.csv", "--app", "haiku"])


def test_claim_server_needs_stripe_key(project, monkeypatch):
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    with pytest.raises(SystemExit, match="STRIPE_SECRET_KEY"):
        main(["claim-server", "--app", "haiku"])


def test_output_survives_a_cp1252_console(project, monkeypatch):
    raw = io.BytesIO()
    console = io.TextIOWrapper(raw, encoding="cp1252", errors="strict")
    monkeypatch.setattr(sys, "stdout", console)
    main(["keygen"])
    main(["issue", "--app", "haiku", "--to", "Ñandú 🦙"])
    console.flush()
    assert raw.getvalue().decode("utf-8").count("LLAVE-") == 1
