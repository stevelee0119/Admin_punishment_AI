"""골든 비교 도구(scripts/golden.py)의 AI 기록·되돌리기(2026-12-27 질문 단위 재편 0단계).

'멈추기'(12-26) 뒤로 턴 안의 AI 호출은 토막 단위 전송(stream=True)을 쓴다. 도구가 그것을 흉내 내지 못하면 AI 호출이 실패해
규칙으로 처리되고, '다름 0'이 나와도 AI 경로를 확인한 것이 아니다. 그래서 도구는 토막 전송을 기록·되돌리고,
테이프에 없는 입력이 있거나 AI 호출이 하나도 없으면 실패로 끝나야 한다.
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import golden as G  # noqa: E402
from app.inference import llm as L  # noqa: E402
from app.dialogue import late_when  # noqa: E402

MSGS = [{"role": "system", "content": "지시"}, {"role": "user", "content": "말"}]


class FakeModel:
    """llama_cpp.Llama 흉내: 한 덩어리 응답과 토막 응답."""

    def __init__(self):
        self.calls = 0

    def create_chat_completion(self, messages, temperature=0, max_tokens=None, stream=False, **kw):
        self.calls += 1
        if not stream:
            return {"choices": [{"message": {"content": '{"a": 1}'}, "finish_reason": "stop"}]}
        return iter([{"choices": [{"delta": {"role": "assistant"}, "finish_reason": None}]},
                     {"choices": [{"delta": {"content": '{"a"'}, "finish_reason": None}]},
                     {"choices": [{"delta": {"content": ": 1}"}, "finish_reason": None}]},
                     {"choices": [{"delta": {}, "finish_reason": "stop"}]}])

    def tokenize(self, b, add_bos=False, **kw):
        return [0] * len(b)

    def n_ctx(self):
        return 4096


def test_streamed_call_is_recorded_and_replayed(tmp_path):
    tape = G.Tape(tmp_path / "t.json", real=FakeModel())
    got = L._chat(tape, "지시", "말", 64, cancel=threading.Event())  # noqa: SLF001 — 제품이 턴 안에서 부르는 방식 그대로
    assert got["message"]["content"] == '{"a": 1}' and got["finish_reason"] == "stop"
    tape.save()

    back = G.Tape(tmp_path / "t.json")
    again = L._chat(back, "지시", "말", 64, cancel=threading.Event())  # noqa: SLF001
    assert again["message"]["content"] == '{"a": 1}' and again["finish_reason"] == "stop"
    assert back.hits == 1 and back.miss == 0


def test_plain_and_streamed_calls_share_one_tape_entry(tmp_path):
    """같은 지시문이면 전송 방식이 달라도 같은 답이다(온도 0): 테이프 열쇠에 전송 방식을 넣지 않는다."""
    tape = G.Tape(tmp_path / "t.json", real=FakeModel())
    L._chat(tape, "지시", "말", 64)  # noqa: SLF001
    tape.save()
    back = G.Tape(tmp_path / "t.json")
    assert L._chat(back, "지시", "말", 64, cancel=threading.Event())["message"]["content"] == '{"a": 1}'  # noqa: SLF001
    assert L._chat(back, "지시", "말", 64)["message"]["content"] == '{"a": 1}'  # noqa: SLF001
    assert back.hits == 2


def test_unknown_input_counts_as_miss(tmp_path):
    tape = G.Tape(tmp_path / "t.json", real=FakeModel())
    L._chat(tape, "지시", "말", 64)  # noqa: SLF001
    tape.save()
    back = G.Tape(tmp_path / "t.json")
    with pytest.raises(RuntimeError):
        L._chat(back, "다른 지시", "말", 64, cancel=threading.Event())  # noqa: SLF001
    assert back.miss == 1 and back.hits == 0


def test_replay_fails_without_ai_calls_or_with_misses(tmp_path):
    tape = G.Tape(tmp_path / "t.json", real=FakeModel())
    L._chat(tape, "지시", "말", 64)  # noqa: SLF001
    tape.save()
    back = G.Tape(tmp_path / "t.json")
    assert G.tape_verdict("replay", back) == 1  # AI 호출이 하나도 없었다: AI 경로를 확인하지 못한 실행
    L._chat(back, "지시", "말", 64)  # noqa: SLF001
    assert G.tape_verdict("replay", back) == 0
    with pytest.raises(RuntimeError):
        L._chat(back, "없는 지시", "말", 64)  # noqa: SLF001
    assert G.tape_verdict("replay", back) == 1  # 테이프에 없는 입력: 지시문이나 AI에 보내는 말이 바뀌었다
    assert G.tape_verdict("rules", None) == 0


def test_sealed_rows_keep_field_hashes_not_values():
    row = {"asked": "committee", "before": {"case/x": "가"}, "case": {"case/x": "나", "subject/name": "홍길동"},
           "msgs": [{"type": "applied", "payload": {"text": "비밀 문장"}}, {"type": "question", "payload": {}}]}
    kept = G.sealed_view(row)
    flat = repr(kept)
    assert "홍길동" not in flat and "비밀 문장" not in flat and "나" not in flat
    assert set(kept["case"]) == {"case/x", "subject/name"} and kept["msgs"] == {"applied": 1, "question": 1}
    other = G.sealed_view({**row, "case": {"case/x": "다", "subject/name": "홍길동"}})
    assert G.sealed_changes(kept, other) == ["case:case/x"]


def test_now_option_pins_the_clock():
    from app.dialogue import late
    undo = G.pin_now("2026-12-27T10:00")
    try:
        assert late_when._now().isoformat(timespec="minutes") == "2026-12-27T10:00"  # noqa: SLF001
    finally:
        undo()
    assert late_when._now().year >= 2026  # noqa: SLF001
