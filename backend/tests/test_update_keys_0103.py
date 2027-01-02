"""서명 키: 공개키를 설치본에 포함, 개인키 암호, 시험 키는 설치본에서 무시(자동 업데이트 작업 2, 2027-01-03). 시험마다 새 키."""
from __future__ import annotations

import base64
import getpass
import json
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat

from app.updates import package as U
from tests.conftest import make_api
from tests.test_release_manifest import RM, VERS, VR, _load

ROOT = Path(__file__).resolve().parents[2]
UK = _load("update_keys")
KEYS = ROOT / "packages/content/trusted_keys.json"


def _answers(monkeypatch, *words):
    """암호를 묻는 차례대로 답한다."""
    it = iter(words)
    monkeypatch.setattr(getpass, "getpass", lambda *_: next(it))


def _run(monkeypatch, mod, *argv):
    monkeypatch.setattr(sys, "argv", ["x", *map(str, argv)])
    return mod.main()


@pytest.fixture
def made(tmp_path, monkeypatch, capsys):
    """암호를 건 새 키. (개인키 파일, 공개키 바이트)"""
    key = tmp_path / "da.key"
    _answers(monkeypatch, "가상-암호-1234", "가상-암호-1234")
    assert _run(monkeypatch, UK, "--out", key, "--key-id", "t1") == 0
    return key, base64.b64decode(capsys.readouterr().out.split('"t1": "')[1].split('"')[0])


def _sign(monkeypatch, tmp_path, key):
    f = tmp_path / "가상.exe"
    f.write_bytes(b"virtual")
    out = tmp_path / "release.json"
    return _run(monkeypatch, RM, "--files", f, "--out", out, "--key", key, "--key-id", "t1"), out


def test_key_with_password_signs_and_verifies(tmp_path, monkeypatch, made):
    key, pub = made
    assert b"ENCRYPTED" in key.read_bytes()
    _answers(monkeypatch, "가상-암호-1234")
    code, out = _sign(monkeypatch, tmp_path, key)
    assert code == 0 and VR.verify(json.loads(out.read_text("utf-8")), {"t1": pub}, tmp_path) == []


def test_wrong_password_stops_with_guide(tmp_path, monkeypatch, made, capsys):
    _answers(monkeypatch, "틀린 암호")
    with pytest.raises(SystemExit) as e:
        _sign(monkeypatch, tmp_path, made[0])
    assert e.value.code == 2 and "암호" in capsys.readouterr().err and not (tmp_path / "release.json").exists()


@pytest.mark.parametrize("words", [("", ""), ("   ", "   "), ("가상-암호-1234", "다른-암호-1234")])
def test_empty_or_mismatched_password_makes_no_key(tmp_path, monkeypatch, words, capsys):
    _answers(monkeypatch, *words)
    assert _run(monkeypatch, UK, "--out", tmp_path / "k", "--key-id", "t1") == 2
    assert "암호" in capsys.readouterr().err and not (tmp_path / "k").exists()


def test_old_key_without_password_still_signs(tmp_path, monkeypatch):
    k = Ed25519PrivateKey.generate()
    old = tmp_path / "old.key"
    old.write_bytes(k.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    code, out = _sign(monkeypatch, tmp_path, old)
    pub = k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    assert code == 0 and VR.verify(json.loads(out.read_text("utf-8")), {"t1": pub}, tmp_path) == []


def test_installed_app_ignores_test_key(monkeypatch):
    monkeypatch.setenv("DA_UPDATE_DEV_PUBKEY", base64.b64encode(b"k" * 32).decode())
    assert "dev-test" in U.trusted_keys(True)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(ROOT / "backend"), raising=False)
    monkeypatch.setattr(U, "content_root", lambda: ROOT / "packages/content")
    assert "dev-test" not in U.trusted_keys(True)


def test_public_keys_are_packed_into_the_installer():
    d = json.loads(KEYS.read_text("utf-8"))
    assert set(d["spare"]) <= set(d["keys"]) and all(len(base64.b64decode(v)) == 32 for v in d["keys"].values())
    assert "'../packages/content/trusted_keys.json', 'content'" in (ROOT / "backend/DisciplineAssistantBackend.spec").read_text("utf-8")
    extra = json.loads((ROOT / "apps/desktop/package.json").read_text("utf-8"))["build"]["extraResources"]
    assert {"from": "../../packages/content/trusted_keys.json", "to": "contracts/trusted_keys.json"} in extra
    assert not (ROOT / "backend/app/updates/trusted_keys.json").exists()


def test_system_check_counts_registered_keys(tmp_path):
    d = make_api(tmp_path).get("/v1/system/check").json()["data"]
    assert d["update_keys"] == len(json.loads(KEYS.read_text("utf-8"))["keys"])
