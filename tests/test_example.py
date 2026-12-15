import importlib.util
from pathlib import Path

import pytest

from llave.keys import issue_key

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "captions"


@pytest.fixture
def captions(tmp_path, monkeypatch):
    monkeypatch.setenv("LLAVE_HOME", str(tmp_path))
    monkeypatch.setenv("LLAVE_FINGERPRINT", "example-machine")
    spec = importlib.util.spec_from_file_location("captions_example", EXAMPLE / "captions.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_demo_key_pair_matches(captions):
    from llave.keys import public_key_of

    private = (EXAMPLE / "demo-seller.key").read_text(encoding="utf-8").strip()
    assert public_key_of(private) == captions.PUBLIC_KEY


def test_free_then_pro(captions, capsys):
    assert captions.main(["soy candles", "-n", "3", "--tone", "fun"]) == 0
    out, err = capsys.readouterr()
    assert out.count("- ") == 1 and "paid version of captions" in err

    private = (EXAMPLE / "demo-seller.key").read_text(encoding="utf-8").strip()
    key = issue_key(private, "captions", "ana@example.com")
    assert captions.main(["license", "activate", key]) == 0
    capsys.readouterr()

    # a fresh run, as if the user started the program again
    assert captions.main(["soy candles", "-n", "3", "--tone", "fun", "--hashtags"]) == 0
    out, err = capsys.readouterr()
    assert out.count("- ") == 3 and "#candles" in out and err == ""


def test_captions_are_deterministic(captions):
    assert captions.write_captions("mugs", 2, "bold") == captions.write_captions("mugs", 2, "bold")
