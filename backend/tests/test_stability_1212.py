"""안정성 보강(2026-12-12 전반 기술 감사 ①: T1·T2·T3·T5).

T1 오래 걸리는 요청(잠금 해제·대화 시작·백업 등)은 이벤트 루프 밖에서 돈다 — 그동안 다른 요청이 멈추지 않는다.
T2 설치본 실행(background_model)은 모델 확인·로딩을 뒤 스레드에서 해 준비 신호를 늦추지 않는다.
T3 모델 차례 기다리기에 상한(WAIT_SECONDS)이 있다 — 넘으면 ModelBusy, 부른 쪽은 규칙으로 계속한다.
T5 운영 로그: 느린 요청·오류·AI 호출 시간을 남기되 사건 내용·검색어(쿼리 문자열)는 남기지 않는다.
"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app import logs
from app.api import app as app_mod, models as models_mod
from app.config import Settings
from app.inference import llm as L
from app.inference.base import AdapterStatus
from app.inference.mock import MockInferenceAdapter
from tests.conftest import FAST_KDF, PASSWORD, TOKEN, make_api, new_case


# ---------- T1: 이벤트 루프를 막지 않음 ----------

def _slow_vs_health(app, slow_path: str, body: dict, headers: dict) -> list[str]:
    """느린 요청을 보낸 직후 /health를 보내 어느 쪽이 먼저 끝나는지 돌려준다."""
    order: list[str] = []

    async def run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as c:
            async def slow():
                await c.post(slow_path, json=body, headers=headers)
                order.append("slow")

            async def quick():
                await asyncio.sleep(0.1)
                await c.get("/health", headers={"X-DA-Token": TOKEN})
                order.append("health")
            await asyncio.gather(slow(), quick())
    asyncio.run(run())
    return order


def test_unlock_does_not_block_other_requests(tmp_path, monkeypatch):
    api = make_api(tmp_path)
    assert api.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).status_code == 201
    app = api.c.app
    st = app.state.da
    real = st.unlock

    def slow_unlock(pw):
        time.sleep(1.0)  # 암호 키 계산·실패 지연을 흉내
        return real(pw)
    monkeypatch.setattr(st, "unlock", slow_unlock)
    st.lock()
    order = _slow_vs_health(app, "/v1/auth/unlock", {"password": PASSWORD}, {"X-DA-Token": TOKEN})
    assert order == ["health", "slow"]


def test_dialogue_start_does_not_block_other_requests(api, monkeypatch):
    c = new_case(api)
    from app.dialogue import engine as dlg
    real = dlg.start_step

    def slow_start(*a, **k):
        time.sleep(1.0)  # AI 추천 호출을 흉내
        return real(*a, **k)
    monkeypatch.setattr(dlg, "start_step", slow_start)
    h = {"X-DA-Token": TOKEN, "X-DA-Session": api.session, "Idempotency-Key": "00000000-0000-4000-8000-0000000000a1"}
    order = _slow_vs_health(api.c.app, f"/v1/cases/{c['id']}/dialogue/start", {"step": 1}, h)
    assert order == ["health", "slow"]


def test_wrong_passwords_are_still_tried_one_at_a_time(tmp_path):
    """잠금 해제는 작업 스레드에서 돌지만 시도는 하나씩(실패 지연이 겹쳐 무력해지지 않게)."""
    api = make_api(tmp_path)
    assert api.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).status_code == 201
    st = api.c.app.state.da
    st.lock()
    inside, peak, lock = [0], [0], threading.Lock()
    real = st._unlock

    def counting(pw):
        with lock:
            inside[0] += 1
            peak[0] = max(peak[0], inside[0])
        try:
            time.sleep(0.05)
            return real(pw)
        finally:
            with lock:
                inside[0] -= 1
    st._unlock = counting
    ts = [threading.Thread(target=lambda: _try(st)) for _ in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert peak[0] == 1


def _try(st):
    try:
        st.unlock("틀린 비밀번호 1234 가나다")
    except Exception:  # noqa: BLE001
        pass


def test_existing_flows_still_work_after_offloading(api):
    """옮긴 요청들의 결과가 예전과 같은지(잠금 → 잠금 해제 → 백업 → 검색 → 대화 시작·되돌리기)."""
    assert api.post("/v1/auth/lock", {}, mutate=False).status_code == 200
    r = api.post("/v1/auth/unlock", {"password": PASSWORD}, mutate=False)
    assert r.status_code == 200, r.text
    api.session = r.json()["data"]["session"]
    bad = api.post("/v1/auth/unlock", {"password": "틀린 비밀번호 1234 가나다"}, mutate=False)
    assert bad.status_code == 401
    assert api.post("/v1/backups", {}).status_code == 201
    assert api.get("/v1/knowledge/search", q="징계").status_code == 200
    c = new_case(api)
    r = api.post(f"/v1/cases/{c['id']}/dialogue/start", {"step": 1})
    assert r.status_code == 201, r.text
    key = "00000000-0000-4000-8000-0000000000b2"
    again = [api.post(f"/v1/cases/{c['id']}/dialogue/start", {"step": 1}, idem=key) for _ in range(2)]
    assert again[0].json()["data"] == again[1].json()["data"]  # 같은 요청 키는 같은 응답(중복 반영 없음)


# ---------- T2: 모델은 준비 신호 뒤에 ----------

class _SlowLlm:
    def __init__(self, manifest_path, verify_cache=None):
        time.sleep(0.6)  # 확인값 계산·로딩을 흉내
        self.model_id = "skt/A.X-4.0-Light"
        self._st = AdapterStatus(True, "skt/A.X-4.0-Light@test:Q4_K_M [AVX2]", "llm", None)

    def status(self):
        return self._st

    def start_warmup(self, prompts):
        pass


def _manifest(tmp: Path) -> Path:
    m = tmp / "model-manifest.json"
    m.write_text(json.dumps({"model_id": "skt/A.X-4.0-Light", "file": "x.gguf", "sha256": "0" * 64}), "utf-8")
    return m


def _ai(c: TestClient) -> dict:
    return c.get("/v1/auth/status", headers={"X-DA-Token": TOKEN}).json()["data"]["ai"]


def test_background_model_load_does_not_delay_start(tmp_path, monkeypatch):
    """모델을 여는 일이 끝나지 않았는데 앱이 켜져 있어야 한다(걸린 시간으로 재면 바쁜 서버에서 틀린다 — 2027-01-02 CI)."""
    gate, loaded = threading.Event(), threading.Event()

    class Held(_SlowLlm):
        def __init__(self, *a, **k):
            gate.wait(30)  # 시험이 열어 줄 때까지 로딩이 끝나지 않는다
            super().__init__(*a, **k)
            loaded.set()
    monkeypatch.setattr(models_mod, "LlamaAdapter", Held)
    s = Settings(profile="production", data_dir=tmp_path / "data", model_manifest=_manifest(tmp_path))
    app = app_mod.create_app(s, TOKEN, kdf_overrides=FAST_KDF, background_model=True)
    assert not loaded.is_set()  # 로딩을 기다리지 않고 켜졌다
    c = TestClient(app, base_url="http://127.0.0.1")
    ai = _ai(c)
    assert ai["available"] is False and "불러오는 중" in ai["reason"]
    gate.set()
    end = time.time() + 30
    while not ai["available"] and time.time() < end:
        time.sleep(0.05)
        ai = _ai(c)
    assert ai["available"] is True and ai["kind"] == "llm"


def test_background_load_failure_is_reported(tmp_path, monkeypatch):
    class Broken(_SlowLlm):
        def __init__(self, *a, **k):
            raise OSError("디스크 오류")
    monkeypatch.setattr(models_mod, "LlamaAdapter", Broken)
    s = Settings(profile="production", data_dir=tmp_path / "data", model_manifest=_manifest(tmp_path))
    c = TestClient(app_mod.create_app(s, TOKEN, kdf_overrides=FAST_KDF, background_model=True), base_url="http://127.0.0.1")
    end = time.time() + 5
    ai = _ai(c)
    while "불러오는 중" in (ai["reason"] or "") and time.time() < end:
        time.sleep(0.05)
        ai = _ai(c)
    assert ai["available"] is False and "불러오지 못했습니다" in ai["reason"]


def test_without_background_flag_model_is_loaded_before_start(tmp_path, monkeypatch):
    """평가 스크립트·시험(background_model 없음)은 예전처럼 앱을 만들 때 모델을 연다."""
    monkeypatch.setattr(models_mod, "LlamaAdapter", _SlowLlm)
    s = Settings(profile="production", data_dir=tmp_path / "data", model_manifest=_manifest(tmp_path))
    c = TestClient(app_mod.create_app(s, TOKEN, kdf_overrides=FAST_KDF), base_url="http://127.0.0.1")
    assert _ai(c)["available"] is True


def test_development_profile_ignores_background_flag(tmp_path):
    s = Settings(profile="development", data_dir=tmp_path / "data")
    c = TestClient(app_mod.create_app(s, TOKEN, kdf_overrides=FAST_KDF, adapter=MockInferenceAdapter(), background_model=True),
                   base_url="http://127.0.0.1")
    assert _ai(c)["available"] is True


# ---------- T3: 모델 차례 기다리기 상한 ----------

def _adapter_with_fake_model() -> L.LlamaAdapter:
    a = L.LlamaAdapter(None)

    class _M:
        def create_chat_completion(self, messages, temperature, max_tokens):
            return {"choices": [{"message": {"content": '{"ok": 1}'}, "finish_reason": "stop"}]}
    a._llm = _M()
    return a


def test_waiting_for_the_model_has_a_limit(monkeypatch):
    monkeypatch.setattr(L, "WAIT_SECONDS", 0.2)
    a = _adapter_with_fake_model()
    a.lock.acquire()  # 다른 요청이 모델을 오래 쓰는 중
    try:
        t0 = time.monotonic()
        with pytest.raises(L.ModelBusy):
            a.complete_json("지시문", "말", {"type": "object"})
        assert time.monotonic() - t0 < 2
        assert a.waiting == 0
    finally:
        a.lock.release()
    assert a.complete_json("지시문", "말", {"type": "object"}) == {"ok": 1}  # 차례가 나면 정상


def test_model_busy_falls_back_to_rules(monkeypatch):
    """AI 호출부는 ModelBusy를 받아 규칙 결과로 계속한다(예: 행위 구조 해석)."""
    monkeypatch.setattr(L, "WAIT_SECONDS", 0.1)
    a = _adapter_with_fake_model()
    from app.dialogue import structure
    a.lock.acquire()
    try:
        assert structure.ask_with(a.complete_json, "11. 3. 후임을 때리고 11. 5. 또 때렸어요.") is None
    finally:
        a.lock.release()


# ---------- T5: 운영 로그 ----------

@pytest.fixture()
def logfile(tmp_path):
    lg = logging.getLogger(logs.LOGGER)
    before = list(lg.handlers)
    path = logs.setup(tmp_path / "logdata")
    yield path
    for h in lg.handlers[:]:
        if h not in before:
            h.close()
            lg.removeHandler(h)


def test_slow_requests_are_logged_without_query_text(api, logfile, monkeypatch):
    monkeypatch.setattr(app_mod, "SLOW_REQUEST_SECONDS", 0.0)
    assert api.get("/v1/knowledge/search", q="비밀검색어가나다").status_code == 200
    text = logfile.read_text("utf-8")
    assert "GET /v1/knowledge/search" in text
    assert "비밀검색어가나다" not in text


def test_ai_calls_are_logged_with_times_only(logfile):
    a = _adapter_with_fake_model()
    a.complete_json("지시문", "사건 내용 비밀 문장", {"type": "object"})
    text = logfile.read_text("utf-8")
    assert "AI 호출 [" in text and "대기" in text
    assert "사건 내용 비밀 문장" not in text and "지시문" not in text


def test_log_setup_survives_unwritable_place(tmp_path):
    f = tmp_path / "file"
    f.write_text("x", "utf-8")
    assert logs.setup(f) is None  # 폴더를 만들 수 없으면 로그 없이 계속
