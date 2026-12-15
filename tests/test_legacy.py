import json

import pytest

from llave.keys import generate_keypair, issue_key
from llave.legacy import Allowlist, build_allowlist, key_hash, read_keys_csv
from llave.providers import Offline, Rejected

FP = "f" * 32


@pytest.fixture(scope="module")
def pair():
    return generate_keypair()


def write(tmp_path, text, name="keys.csv"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_reads_lemonsqueezy_and_gumroad_style_exports(tmp_path):
    ls = write(tmp_path, "Order,Key,Status\n1,ABC-123,active\n2, DEF-456 ,active\n3,ABC-123,active\n4,,x\n")
    assert read_keys_csv(ls) == ["ABC-123", "DEF-456"]
    gumroad = write(tmp_path, "﻿Purchase ID,License Key\np1,G-1\n", "g.csv")
    assert read_keys_csv(gumroad) == ["G-1"]
    single = write(tmp_path, "whatever\nK-9\n", "s.csv")
    assert read_keys_csv(single) == ["K-9"]


def test_column_errors(tmp_path):
    path = write(tmp_path, "a,b\n1,2\n")
    with pytest.raises(ValueError, match="--column"):
        read_keys_csv(path)
    with pytest.raises(ValueError, match="No column"):
        read_keys_csv(path, column="c")
    assert read_keys_csv(path, column="b") == ["2"]


def test_allowlist_holds_hashes_not_keys(pair):
    private, public = pair
    data = build_allowlist(private, "haiku", ["ABC-123", "DEF-456"], plan="pro", source="lemonsqueezy")
    text = json.dumps(data)
    assert "ABC-123" not in text
    assert key_hash("haiku", "ABC-123") in data["hashes"]
    allow = Allowlist.load(data, public, "haiku")
    assert "ABC-123" in allow and " ABC-123\n" in allow and "XYZ" not in allow
    assert len(allow) == 2 and allow.source == "lemonsqueezy"


def test_edited_allowlist_is_refused(pair, tmp_path):
    private, public = pair
    data = build_allowlist(private, "haiku", ["ABC-123"])
    data["hashes"].append(key_hash("haiku", "FREE-KEY"))
    with pytest.raises(ValueError, match="edited"):
        Allowlist.load(data, public, "haiku")
    path = tmp_path / "legacy.json"
    path.write_text(json.dumps(build_allowlist(private, "other", ["A"])), encoding="utf-8")
    with pytest.raises(ValueError, match="not 'haiku'"):
        Allowlist.load(path, public, "haiku")


def test_offline_provider_accepts_legacy_and_new_keys(pair, tmp_path):
    private, public = pair
    path = tmp_path / "legacy.json"
    path.write_text(
        json.dumps(build_allowlist(private, "haiku", ["OLD-KEY-1"], plan="lifetime")), encoding="utf-8"
    )
    provider = Offline(public, "haiku", legacy=path)
    assert provider.activate("OLD-KEY-1", "pc", FP).plan == "lifetime"
    assert provider.activate(issue_key(private, "haiku", "new buyer"), "pc", FP).customer == "new buyer"
    with pytest.raises(Rejected) as err:
        provider.validate("OLD-KEY-2", "legacy", FP)
    assert err.value.reason == "not-found"
