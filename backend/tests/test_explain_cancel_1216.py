"""AI 설명 '멈추기'(2026-12-16): 만드는 중인 설명을 사용자가 멈출 수 있다. 글을 흘려 보이지는 않는다(검사 전 글 노출 금지)."""
from __future__ import annotations

import threading
import time

import pytest

from app.api import routes_dialogue as RD
from app.inference import explainer as X
from app.inference import llm as L
from tests.test_qa_highlight import SRC, _cited
from tests.test_dialogue_review import _new


class _FakeLlama:
    """토큰 하나씩 내는 가짜 llama(stream). stream이 아니면 한 번에 돌려준다."""

    def __init__(self, tokens, delay=0.0):
        self.tokens, self.delay, self.made, self.closed = tokens, delay, 0, False

    def create_chat_completion(self, messages, temperature, max_tokens, stream=False):
        if not stream:
            return {"choices": [{"message": {"role": "assistant", "content": "".join(self.tokens)}, "finish_reason": "stop"}]}
        fake = self

        def gen():
            try:
                for i, t in enumerate(fake.tokens):
                    time.sleep(fake.delay)
                    fake.made += 1
                    yield {"choices": [{"delta": {"content": t}, "finish_reason": "stop" if i == len(fake.tokens) - 1 else None}]}
            finally:
                fake.closed = True
        return gen()


def test_stream_with_cancel_gives_same_text_as_one_shot():
    """멈추지 않으면 토큰마다 확인하며 만든 글이 한 번에 만든 글과 같다."""
    llm = _FakeLlama(["출석", "통지서는 ", "3일 전", "입니다. [1]"])
    one = L._chat(llm, "s", "u", 10)
    st = L._chat(llm, "s", "u", 10, cancel=threading.Event())
    assert st["message"]["content"] == one["message"]["content"] and st["finish_reason"] == "stop"


def test_cancel_stops_generation_and_closes():
    llm = _FakeLlama([str(i) for i in range(200)], delay=0.005)
    stop = threading.Event()
    threading.Timer(0.05, stop.set).start()
    with pytest.raises(L.Cancelled):
        L._chat(llm, "s", "u", 400, cancel=stop)
    assert llm.made < 200 and llm.closed  # 끝까지 만들지 않고 생성기를 닫았다


def test_cancel_before_start_does_not_run():
    llm = _FakeLlama(["x"])
    stop = threading.Event(); stop.set()
    with pytest.raises(L.Cancelled):
        L._chat(llm, "s", "u", 10, cancel=stop)
    assert llm.made == 0


def test_explainer_returns_cancelled_state():
    def complete(s, u, c):
        c.set()
        raise L.Cancelled
    r = X.Explainer(complete, cancellable=True).explain("언제까지?", SRC, cancel=threading.Event())
    assert r["state"] == "cancelled" and r["text"] == ""
    # 멈출 수 없는 가짜 함수(시험·개발 Mock)도 시작 전 멈춤은 지킨다
    stop = threading.Event(); stop.set()
    assert X.Explainer(lambda s, u: "x [1]").explain("q", SRC, cancel=stop)["state"] == "cancelled"
    assert X.Explainer(lambda s, u: "3일 전입니다. [1]").explain("q", SRC)["state"] == "ok"


def test_route_cancel_then_retry(api, monkeypatch):
    """설명 중 '멈추기' → 상태 cancelled(원문·강조 그대로) → '다시 만들기'로 설명이 생긴다."""
    started = threading.Event()

    def slow(s, u, c):
        started.set()
        for _ in range(400):
            if c is not None and c.is_set():
                raise L.Cancelled
            time.sleep(0.01)
        return "출석통지서는 개최일 3일 전에 도달해야 합니다. [1]"
    monkeypatch.setattr(X, "get", lambda: X.Explainer(slow, cancellable=True))
    c = _new(api)
    ans, _u = _cited(api, c)
    hl = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/highlight", {}).json()["data"]
    assert hl["payload"]["explanation"]["state"] == "pending"

    # 만드는 중이 아니면 멈출 것이 없다
    r0 = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/explain/cancel", {})
    assert r0.status_code == 200 and r0.json()["data"]["stopping"] is False

    def stopper():
        started.wait(5)
        api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/explain/cancel", {})
    t = threading.Thread(target=stopper); t.start()
    t0 = time.monotonic()
    d = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/explain", {}).json()["data"]
    t.join()
    assert time.monotonic() - t0 < 3  # 4초짜리 생성을 기다리지 않고 멈췄다
    assert d["payload"]["explanation"]["state"] == "cancelled"
    assert d["payload"]["state"] == hl["payload"]["state"] and d["payload"].get("picks") == hl["payload"].get("picks")
    assert not RD._EXPLAINING  # 멈춤 신호를 남기지 않는다

    # retry 없이 부르면 다시 만들지 않는다
    again = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/explain", {}).json()["data"]
    assert again["payload"]["explanation"]["state"] == "cancelled"
    # 다시 만들기
    monkeypatch.setattr(X, "get", lambda: X.Explainer(lambda s, u, c=None: "출석통지서는 개최일 3일 전에 도달해야 합니다. [1]",
                                                       cancellable=True))
    done = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/explain", {"retry": True}).json()["data"]
    assert done["payload"]["explanation"]["state"] == "ok" and "3일 전" in done["payload"]["explanation"]["text"]
