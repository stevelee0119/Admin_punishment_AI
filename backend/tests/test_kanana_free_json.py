"""사용자 결정(2026-11-30): JSON 문법 제약(response_format)을 쓰지 않는다. 자유 생성 결과에서 JSON을 찾아 읽고, 형식이 틀리면 1회 다시 묻는다."""
from __future__ import annotations

import pytest

from app.inference import kanana as K


class FakeLlm:
    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = []

    def create_chat_completion(self, **kw):
        self.calls.append(kw)
        return {"choices": [{"message": {"content": self.outputs.pop(0)}, "finish_reason": "stop"}]}


def _adapter(outputs):
    a = K.KananaAdapter(None)
    a._llm = FakeLlm(outputs)  # noqa: SLF001
    return a


def test_no_response_format_and_tolerant_parse():
    a = _adapter(['네, 답입니다.\n```json\n{"found": true, "picks": ["1-1"]}\n```'])
    d = a.complete_json("s", "u", {"type": "object", "required": ["found", "picks"]})
    assert d == {"found": True, "picks": ["1-1"]}
    assert all("response_format" not in c for c in a._llm.calls)  # noqa: SLF001


def test_retry_once_on_bad_output_then_fail():
    a = _adapter(["형식 없음", '{"found": true, "picks": []}'])
    assert a.complete_json("s", "u", {"required": ["found"]})["found"] is True
    a = _adapter(["형식 없음", "{깨진"])
    with pytest.raises(ValueError):
        a.complete_json("s", "u", {"required": ["found"]})


def test_missing_required_key_is_failure():
    a = _adapter(['{"x": 1}', '{"x": 2}'])
    with pytest.raises(ValueError):
        a.complete_json("s", "u", {"required": ["found"]})


def test_rewrite_and_extract_items_free():
    a = _adapter(['{"text": "징계혐의자는 … 하였다."}'])
    assert a.rewrite("s", "u", {"required": ["text"]}).startswith("징계혐의자는")
    a = _adapter(['결과: {"items": [{"name": "장소", "quote": "2생활관"}]} 끝'])
    assert K.extract_items(a, "s", {"required": ["items"]}, "2생활관이요") == [{"name": "장소", "quote": "2생활관"}]
    assert all("response_format" not in c for c in a._llm.calls)  # noqa: SLF001


class SeqLlm(FakeLlm):
    """출력마다 finish_reason을 정할 수 있는 가짜 모델."""

    def create_chat_completion(self, **kw):
        self.calls.append(kw)
        content, reason = self.outputs.pop(0)
        return {"choices": [{"message": {"content": content}, "finish_reason": reason}]}


def test_retry_changes_input_on_format_error():
    """(2026-12-02) 온도 0에서는 같은 입력을 다시 넣으면 같은 답이 나온다. 재시도는 앞 답 뒤에 'JSON만 다시' 지시를 붙인다."""
    a = K.KananaAdapter(None)
    a._llm = SeqLlm([("형식 없음", "stop"), ('{"found": true, "picks": []}', "stop")])  # noqa: SLF001
    assert a.complete_json("s", "u", {"required": ["found"]})["found"] is True
    first, second = a._llm.calls  # noqa: SLF001
    assert len(first["messages"]) == 2
    assert second["messages"][:2] == first["messages"]  # 앞부분은 같음(다시 계산하지 않음)
    assert second["messages"][2] == {"role": "assistant", "content": "형식 없음"}
    assert second["messages"][3]["role"] == "user" and "JSON" in second["messages"][3]["content"]


def test_retry_doubles_tokens_on_truncation():
    a = K.KananaAdapter(None)
    a._llm = SeqLlm([('{"found": tr', "length"), ('{"found": true}', "stop")])  # noqa: SLF001
    assert a.complete_json("s", "u", {"required": ["found"]}, max_tokens=64)["found"] is True
    assert [c["max_tokens"] for c in a._llm.calls] == [64, 128]  # noqa: SLF001
    assert len(a._llm.calls[1]["messages"]) == 2  # noqa: SLF001
    a._llm = SeqLlm([("x", "length"), ("y", "length")])  # noqa: SLF001
    with pytest.raises(ValueError):
        a.complete_json("s", "u", {"required": ["found"]})


def test_extract_retry_uses_fix_instruction():
    a = K.KananaAdapter(None)
    good = '{"intent": "facts", "candidates": [], "unanswered_fields": [], "clarification": null}'
    a._llm = SeqLlm([("모르겠습니다", "stop"), (good, "stop")])  # noqa: SLF001
    assert a.extract("상병 김가상", {}).intent == "facts"
    assert a._llm.calls[1]["messages"][-1]["content"] == K.FIX_JSON  # noqa: SLF001


def test_n_threads_physical_cores_and_manifest_override(monkeypatch):
    assert K.physical_cores() >= 1
    assert K.n_threads({"n_threads": 3}) == 3
    monkeypatch.setattr(K, "physical_cores", lambda: 6)
    assert K.n_threads({}) == 6 and K.n_threads({"n_threads": None}) == 6 and K.n_threads({"n_threads": "x"}) == 6


def test_complete_text_yields_to_waiting_requests(monkeypatch):
    """AI 설명은 기다리는 요청(대화 정보 추출 등)이 있으면 먼저 쓰게 한다."""
    import time
    a = _adapter(["설명"])
    a.waiting = 1
    slept = []
    monkeypatch.setattr(time, "sleep", lambda s: slept.append(s) or (setattr(a, "waiting", 0) if len(slept) >= 3 else None))
    assert a.complete_text("s", "u", 10, yield_to_waiting=True) == "설명"
    assert len(slept) == 3
