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
