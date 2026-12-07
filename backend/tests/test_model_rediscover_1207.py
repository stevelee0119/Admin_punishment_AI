"""프로그램을 켠 뒤에 AI 모델을 설치한 경우(2026-12-07 사용자 보고).

install_all.cmd는 ① 설치 파일 → ② 모델 설치 순서인데, 설치 마지막 화면이 프로그램을 바로 실행해
백엔드가 모델 설치 전에 시작한다. 예전에는 시작할 때 한 번만 모델을 찾아 'AI 사양 확인에서 사용 불가 —
모델 manifest가 지정되지 않았습니다.'가 프로그램을 다시 켤 때까지 남았다.
이제 시작할 때 모델이 없었으면 요청이 올 때 같은 위치를 다시 찾아, 찾으면 뒤에서 확인한 뒤 바로 쓴다.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app import config
from app.api import app as app_mod
from app.config import Settings
from app.inference.base import AdapterStatus
from tests.conftest import FAST_KDF, TOKEN


def _client(settings: Settings) -> TestClient:
    return TestClient(app_mod.create_app(settings, TOKEN, kdf_overrides=FAST_KDF), base_url="http://127.0.0.1")


def _ai(c: TestClient) -> dict:
    r = c.get("/v1/auth/status", headers={"X-DA-Token": TOKEN})
    assert r.status_code == 200, r.text
    return r.json()["data"]["ai"]


class _FakeKanana:
    """모델을 실제로 올리지 않는 대역(경로만 기억). 확인값 검사 시간을 흉내 내려고 잠깐 멈춘다."""
    made: list[Path] = []

    def __init__(self, manifest_path, verify_cache=None):
        self.manifest_path = manifest_path
        if manifest_path is None:
            self._st = AdapterStatus(False, "none", "kanana", "모델 manifest가 지정되지 않았습니다.")
            return
        time.sleep(0.05)
        _FakeKanana.made.append(manifest_path)
        self.model_id = "skt/A.X-4.0-Light"
        self._st = AdapterStatus(True, "skt/A.X-4.0-Light@test:Q4_K_M [AVX2]", "kanana", None)

    def status(self):
        return self._st

    def start_warmup(self, prompts):
        pass


def _place_model(root: Path) -> Path:
    d = root / "models" / "ax4"
    d.mkdir(parents=True)
    m = d / "model-manifest.json"
    m.write_text(json.dumps({"model_id": "skt/A.X-4.0-Light", "file": "x.gguf", "sha256": "0" * 64}), "utf-8")
    return m


def _wait_available(c: TestClient, seconds: float = 5.0) -> dict:
    end = time.time() + seconds
    ai = _ai(c)
    while not ai["available"] and time.time() < end:
        time.sleep(0.05)
        ai = _ai(c)
    return ai


def test_model_installed_after_start_is_found_without_restart(tmp_path, monkeypatch):
    monkeypatch.setattr(app_mod, "KananaAdapter", _FakeKanana)
    _FakeKanana.made = []
    pd = tmp_path / "ProgramData" / "DisciplineAssistant"
    cand = pd / "models" / "ax4" / "model-manifest.json"
    c = _client(Settings(profile="production", data_dir=tmp_path / "data", model_search=(cand,)))
    ai = _ai(c)
    assert ai["available"] is False
    # 사용자에게 보이는 이유: 내부 용어(manifest) 대신 찾은 곳과 할 일
    assert "manifest" not in ai["reason"]
    assert str(cand.parent) in ai["reason"]
    # 프로그램이 켜진 채로 모델 설치
    _place_model(pd)
    ai = _wait_available(c)
    assert ai["available"] is True, ai
    assert _FakeKanana.made == [cand]


def test_no_search_when_model_given_or_settings_built_directly(tmp_path, monkeypatch):
    """시험·개발에서 직접 만든 설정(찾을 곳 없음)은 다시 찾지 않는다 — 저장소의 실제 4.4GB 모델을 시험 중에 올리지 않게."""
    monkeypatch.setattr(app_mod, "KananaAdapter", _FakeKanana)
    _FakeKanana.made = []
    c = _client(Settings(profile="production", data_dir=tmp_path / "data"))
    for _ in range(3):
        assert _ai(c)["available"] is False
    assert _FakeKanana.made == []


def test_found_model_that_fails_check_is_not_rechecked_every_request(tmp_path, monkeypatch):
    """확인값이 맞지 않는 모델은 파일이 바뀌기 전까지 다시 계산하지 않는다(4.4GB를 요청마다 읽지 않게)."""
    calls: list[Path] = []

    class Bad(_FakeKanana):
        def __init__(self, manifest_path, verify_cache=None):
            if manifest_path is not None:
                calls.append(manifest_path)
            self._st = AdapterStatus(False, "none", "kanana", "모델 파일 해시가 manifest와 다릅니다.")

    monkeypatch.setattr(app_mod, "KananaAdapter", Bad)
    pd = tmp_path / "pd"
    cand = pd / "models" / "ax4" / "model-manifest.json"
    c = _client(Settings(profile="production", data_dir=tmp_path / "data", model_search=(cand,)))
    _place_model(pd)
    end = time.time() + 3
    while not calls and time.time() < end:
        _ai(c)
        time.sleep(0.05)
    time.sleep(0.2)
    for _ in range(5):
        ai = _ai(c)
    assert len(calls) == 1
    assert ai["available"] is False and "해시" in ai["reason"]


def test_load_settings_lists_install_folder_and_programdata(tmp_path, monkeypatch):
    """데스크톱이 넘긴 찾을 곳(설치 폴더 models\\ax4 등)과 ProgramData를 찾을 곳으로 둔다. 시작 때 있으면 바로 쓴다."""
    inst = tmp_path / "inst" / "models" / "ax4" / "model-manifest.json"
    pd = tmp_path / "pd"
    monkeypatch.delenv("DA_MODEL_MANIFEST", raising=False)
    monkeypatch.delenv("DA_USE_MOCK", raising=False)
    monkeypatch.setenv("DA_MODEL_CANDIDATES", str(inst))
    monkeypatch.setenv("ProgramData", str(pd))
    monkeypatch.setenv("DA_DATA_DIR", str(tmp_path / "data"))
    s = config.load_settings()
    assert inst in s.model_search
    assert pd / "DisciplineAssistant" / "models" / "ax4" / "model-manifest.json" in s.model_search
    # 데스크톱이 넘긴 곳(설치 폴더)이 먼저다
    m = _place_model(tmp_path / "inst")
    assert m == inst and config.load_settings().model_manifest == inst
    assert config.find_model_manifest((pd / "x" / "model-manifest.json", inst)) == inst
    # 직접 지정·개발 Mock은 다시 찾지 않는다
    monkeypatch.setenv("DA_MODEL_MANIFEST", str(m))
    assert config.load_settings().model_search == ()
    monkeypatch.delenv("DA_MODEL_MANIFEST")
    monkeypatch.setenv("DA_USE_MOCK", "1")
    assert config.load_settings().model_search == ()
