"""모델 확인값 캐시: 처음에만 sha256을 계산하고, 파일 크기·수정 시각이 같으면 다시 읽지 않는다. 파일이 바뀌면 다시 확인한다."""
from __future__ import annotations

import hashlib
import json

import pytest

from app.inference import llm as K


@pytest.fixture(autouse=True)
def _any_model(monkeypatch):
    monkeypatch.setattr(K, "pinned", lambda _m, _role: True)  # 여기서는 확인값 계산·캐시만 본다(고정값 대조는 test_priority2_1217.py)


def _setup(tmp_path, data: bytes, sha: str | None = None):
    g = tmp_path / "m.gguf"
    g.write_bytes(data)
    man = tmp_path / "model-manifest.json"
    man.write_text(json.dumps({"model_id": "t", "file": "m.gguf", "sha256": sha or hashlib.sha256(data).hexdigest()}), "utf-8")
    return g, man


def test_hash_once_then_cached(tmp_path, monkeypatch):
    g, man = _setup(tmp_path, b"model-bytes")
    cache = tmp_path / "data" / "model-verified.json"
    calls = []
    real = hashlib.sha256
    monkeypatch.setattr(K.hashlib, "sha256", lambda *a: calls.append(1) or real(*a))
    K.LlamaAdapter(man, verify_cache=cache)  # llama-cpp 로딩 실패 여부와 관계없이 확인 단계는 끝난다
    assert cache.exists() and len(calls) == 1
    K.LlamaAdapter(man, verify_cache=cache)
    assert len(calls) == 1  # 두 번째는 다시 계산하지 않음


def test_changed_file_is_rechecked(tmp_path):
    g, man = _setup(tmp_path, b"model-bytes")
    cache = tmp_path / "model-verified.json"
    K.LlamaAdapter(man, verify_cache=cache)
    g.write_bytes(b"tampered-bytes!")  # 크기가 바뀜 → 다시 계산 → 해시 불일치
    a = K.LlamaAdapter(man, verify_cache=cache)
    assert not a.status().available and "해시" in (a.status().reason or "")


def test_wrong_hash_not_cached(tmp_path):
    g, man = _setup(tmp_path, b"model-bytes", sha="0" * 64)
    cache = tmp_path / "model-verified.json"
    a = K.LlamaAdapter(man, verify_cache=cache)
    assert not a.status().available and not cache.exists()


def test_mock_mode_does_not_auto_find_model(monkeypatch):
    """(2026-12-02) 개발 Mock(DA_USE_MOCK=1)에서는 저장소의 models/ax4를 스스로 찾지 않는다(A.X 4.4GB를 올리던 문제)."""
    from app import config
    monkeypatch.delenv("DA_MODEL_MANIFEST", raising=False)
    monkeypatch.setenv("DA_USE_MOCK", "1")
    assert config.load_settings().model_manifest is None
