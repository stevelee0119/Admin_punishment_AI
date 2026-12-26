"""대화 '멈추기'(2026-12-26 사용자 요청): AI가 말을 읽는 동안 멈추면 아무것도 저장하지 않는다. 값이 반영된 뒤에는 끝까지 처리한다."""
from __future__ import annotations

import threading
import time
import uuid
from pathlib import Path

import pytest

from app.api import routes_dialogue as RD
from app.inference import llm as L
from fastapi.testclient import TestClient

from app.config import Settings
from app.api.app import create_app
from app.inference.base import AdapterStatus
from tests.conftest import FAST_KDF, PASSWORD, TOKEN, Api
from tests.test_dialogue_review import _new

SAID = "행정반에서 폰을 쓰다가 걸렸는데 그때 옆에 있던 사람은 못 봤고 날짜는 11월 3일로 들었어요"  # 규칙이 다 읽지 못해 AI를 부르는 말


class _Slow:
    """토큰을 천천히 내는 가짜 모델. on_call: 부를 때마다 할 일."""

    def __init__(self, n=400, delay=0.01, on_call=None):
        self.n, self.delay, self.calls, self.on_call, self.streamed = n, delay, 0, on_call, 0

    def create_chat_completion(self, messages, temperature, max_tokens, stream=False):
        self.calls += 1
        if self.on_call:
            self.on_call()
        if not stream:
            return {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]}
        self.streamed += 1

        def gen():
            for i in range(self.n):
                time.sleep(self.delay)
                yield {"choices": [{"delta": {"content": "{}" if i == 0 else " "}, "finish_reason": None}]}
        return gen()


def _adapter(fake) -> L.LlamaAdapter:
    a = L.LlamaAdapter(None)
    a._llm, a._status = fake, AdapterStatus(True, "test", "llm", None)
    global _LAST
    _LAST = a
    return a


def _rows(api, cid):
    db = api.c.app.state.da.require(api.session).db
    return ([tuple(r) for r in db.q("SELECT * FROM chat_messages WHERE case_id = ? ORDER BY rowid", (cid,))],
            sorted(tuple(r) for r in db.q("SELECT * FROM draft_inputs WHERE case_id = ?", (cid,))),
            [tuple(r) for r in db.q("SELECT * FROM case_facts WHERE case_id = ?", (cid,))],
            db.q1("SELECT revision FROM cases WHERE id = ?", (cid,))["revision"])


def _talk(tmp: Path, fake):
    app = create_app(Settings(profile="development", data_dir=tmp), TOKEN, kdf_overrides=FAST_KDF, adapter=_adapter(fake))
    api = Api(TestClient(app, base_url="http://127.0.0.1"))
    api.session = api.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
    c = _new(api)
    assert api.post(f"/v1/cases/{c['id']}/dialogue/start", {"step": 1}).status_code == 201
    return api, c


def _send(api, c, text=SAID, key=None):
    rev = api.get(f"/v1/cases/{c['id']}").json()["data"]["revision"]
    return api.post(f"/v1/cases/{c['id']}/dialogue/messages", {"step": 1, "text": text, "expected_revision": rev}, idem=key)


def _cancel_when(api, c, ready: threading.Event, got: list):
    def go():
        assert ready.wait(20)
        got.append(api.post(f"/v1/cases/{c['id']}/dialogue/cancel").json()["data"]["stopping"])
    t = threading.Thread(target=go)
    t.start()
    return t


def test_stop_while_ai_reads_saves_nothing_and_same_text_can_be_sent_again(tmp_path):
    ready, got = threading.Event(), []
    fake = _Slow(on_call=ready.set)
    api, c = _talk(tmp_path, fake)
    ready.clear()
    before, key = _rows(api, c["id"]), str(uuid.uuid4())
    t = _cancel_when(api, c, ready, got)
    t0 = time.monotonic()
    r = _send(api, c, key=key)
    t.join()
    assert r.status_code == 409 and r.json()["error"]["code"] == "TURN_STOPPED"
    assert got == [True] and time.monotonic() - t0 < 3  # 한 번에 4초 걸리는 호출을 기다리지 않는다
    assert _rows(api, c["id"]) == before  # 내 말·질문·대화 상태·사건 값이 보내기 전과 같다
    assert not RD._TURNS
    fake.delay = 0
    again = _send(api, c, key=key)  # 멈춘 응답은 저장하지 않으므로 같은 요청이 다시 처리된다
    assert again.status_code == 201 and any((m.get("payload") or {}).get("text") == SAID for m in again.json()["data"])


def test_stop_while_waiting_for_the_model(tmp_path):
    """뒤에서 도는 미리 계산이 모델을 쓰고 있어 차례를 기다리는 중에도 멈춘다."""
    api, c = _talk(tmp_path, _Slow(delay=0))
    got, waiting, a = [], threading.Event(), _LAST
    before = _rows(api, c["id"])
    a.lock.acquire()
    try:
        def watch():
            while not a.waiting:
                time.sleep(0.01)
            waiting.set()
        threading.Thread(target=watch, daemon=True).start()
        t = _cancel_when(api, c, waiting, got)
        r = _send(api, c)
        t.join()
    finally:
        a.lock.release()
    assert r.json()["error"]["code"] == "TURN_STOPPED" and got == [True] and _rows(api, c["id"]) == before


def test_no_turn_nothing_to_stop(tmp_path):
    api, c = _talk(tmp_path, _Slow(delay=0))
    assert api.post(f"/v1/cases/{c['id']}/dialogue/cancel").json()["data"]["stopping"] is False


def test_after_values_are_applied_the_turn_finishes():
    """값이 반영된 뒤(can_stop 거짓)의 AI 호출은 멈춤 신호를 받아도 끝까지 간다(반쯤 저장된 채 끊기지 않게)."""
    fake = _Slow(delay=0)
    a = _adapter(fake)
    with L.stoppable(L.TurnStop(lambda: False)) as turn:
        turn.event.set()
        assert a.complete_json("s", "u", {}) == {}
    with L.stoppable(L.TurnStop()) as turn:
        turn.event.set()
        with pytest.raises(L.TurnStopped):
            a.complete_json("s", "u", {})


def test_outside_a_turn_generation_is_unchanged():
    fake = _Slow(delay=0)
    assert _adapter(fake).complete_json("s", "u", {}) == {} and fake.streamed == 0
