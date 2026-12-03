"""계획 4 Task 2: 설치본 반입 목록·Ed25519 서명 검증 도구. 가상 파일, 시험마다 새 키."""
from __future__ import annotations

import base64
import importlib.util
import json
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat

ROOT = Path(__file__).resolve().parents[2]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


RM, VR = _load("release_manifest"), _load("verify_release")
VERS = {"app_version": "0.1.0", "electron": "45.5.0", "chromium": "156.0.8078.109", "node": "24.22.3", "backend": "0.1.0"}


def _key():
    k = Ed25519PrivateKey.generate()
    pem = k.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    pub = k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return pem, pub


def _setup(tmp_path):
    f = tmp_path / "DisciplineAssistant-Setup-가상.exe"
    f.write_bytes(b"virtual installer bytes" * 100)
    pem, pub = _key()
    signed = RM.sign(RM.build([f], VERS), pem, "test-1")
    return f, signed, {"test-1": pub}


def test_roundtrip(tmp_path):
    f, signed, keys = _setup(tmp_path)
    assert VR.verify(signed, keys, tmp_path) == []


def test_tampered_manifest_rejected(tmp_path):
    f, signed, keys = _setup(tmp_path)
    h = signed["manifest"]["files"][0]["sha256"]
    signed["manifest"]["files"][0]["sha256"] = ("0" if h[0] != "0" else "1") + h[1:]
    assert any("서명" in p for p in VR.verify(signed, keys, tmp_path))


def test_tampered_file_rejected(tmp_path):
    f, signed, keys = _setup(tmp_path)
    b = bytearray(f.read_bytes()); b[0] ^= 1; f.write_bytes(bytes(b))
    assert any("해시" in p for p in VR.verify(signed, keys, tmp_path))


def test_unknown_key_rejected(tmp_path):
    f, signed, keys = _setup(tmp_path)
    assert any("알 수 없는 서명 키" in p for p in VR.verify(signed, {"other": keys["test-1"]}, tmp_path))


def test_manifest_records_versions(tmp_path):
    f, signed, keys = _setup(tmp_path)
    m = signed["manifest"]
    assert m["electron"] == "45.5.0" and m["type"] == "app-release" and m["files"][0]["name"] == f.name
    json.dumps(signed, ensure_ascii=False)
    assert base64.b64decode(signed["signature"])
